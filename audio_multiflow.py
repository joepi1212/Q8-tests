"""Independent, destination-verified AES67 meters sharing UDP ports safely.
Windows WSARecvMsg is a native OS API; no external runtime or driver required.
"""
import socket, ipaddress, sys, select, threading, struct, ctypes, uuid
from audio_meter import Meter

class PacketReader:
    def __init__(self,sock):
        self.sock=sock
        if sys.platform=='win32': self._windows_setup()
        elif sys.platform.startswith('linux'):sock.setsockopt(socket.IPPROTO_IP,8,1)
        else:raise OSError('Destination-verified multicast is supported on Windows and Linux only.')
    def _windows_setup(self):
        C=ctypes; DWORD=C.c_uint32; SOCKET=C.c_size_t
        class BUF(C.Structure):_fields_=[('len',DWORD),('buf',C.c_void_p)]
        class MSG(C.Structure):_fields_=[('name',C.c_void_p),('namelen',C.c_int),('lpBuffers',C.POINTER(BUF)),('dwBufferCount',DWORD),('Control',BUF),('dwFlags',DWORD)]
        self.BUF,self.MSG=BUF,MSG;self.dll=C.WinDLL('Ws2_32.dll'); self.dll.WSAGetLastError.restype=C.c_int
        self.sock.setsockopt(socket.IPPROTO_IP,19,1) # IP_PKTINFO
        ioctl=self.dll.WSAIoctl;ioctl.argtypes=[SOCKET,DWORD,C.c_void_p,DWORD,C.c_void_p,DWORD,C.POINTER(DWORD),C.c_void_p,C.c_void_p];ioctl.restype=C.c_int
        guid=C.create_string_buffer(uuid.UUID('f689d7c8-6f1f-436b-8a53-e54fe351c322').bytes_le,16);fn=C.c_void_p();n=DWORD()
        if ioctl(self.sock.fileno(),0xC8000006,C.byref(guid),16,C.byref(fn),C.sizeof(fn),C.byref(n),None,None)!=0 or not fn.value:raise OSError(self.dll.WSAGetLastError(),'WSARecvMsg unavailable')
        self.recvfn=C.WINFUNCTYPE(C.c_int,SOCKET,C.POINTER(MSG),C.POINTER(DWORD),C.c_void_p,C.c_void_p)(fn.value)
        self.data=C.create_string_buffer(65535);self.control=C.create_string_buffer(256);self.addr=C.create_string_buffer(128)
    def read(self):
        if sys.platform=='win32':
            C=ctypes; b=self.BUF(len(self.data),C.addressof(self.data)); m=self.MSG(C.addressof(self.addr),len(self.addr),C.pointer(b),1,self.BUF(len(self.control),C.addressof(self.control)),0);n=C.c_uint32()
            if self.recvfn(self.sock.fileno(),C.byref(m),C.byref(n),None,None)!=0:
                err=self.dll.WSAGetLastError()
                if err==10035:raise BlockingIOError()
                raise OSError(err,'WSARecvMsg failed')
            if m.dwFlags & (0x0100|0x0200):return None
            raw=self.control.raw[:m.Control.len];align=C.sizeof(C.c_size_t);header=align+8;offset=0;dst=None;idx=0
            while offset+header<=len(raw):
                length=int.from_bytes(raw[offset:offset+align],sys.byteorder);level,typ=struct.unpack_from('=ii',raw,offset+align)
                if length<header or offset+length>len(raw):break
                if level==socket.IPPROTO_IP and typ==19 and length>=header+8:dst=socket.inet_ntoa(raw[offset+header:offset+header+4]);idx=struct.unpack_from('=I',raw,offset+header+4)[0];break
                offset+=(length+align-1)//align*align
            if not dst or m.namelen<8:return None
            return self.data.raw[:n.value],socket.inet_ntoa(self.addr.raw[4:8]),dst,idx
        data,anc,flags,addr=self.sock.recvmsg(65535,128)
        if flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC):return None
        for level,typ,val in anc:
            if level==socket.IPPROTO_IP and typ==8 and len(val)>=12:return data,addr[0],socket.inet_ntoa(val[8:12]),struct.unpack_from('=I',val)[0]
        return None

class PortReceiver:
    def __init__(self,port,interface):
        self.memberships={};self.indices={};self.lock=threading.Lock();self.meters={};self.error=None;self.stop=threading.Event();self.sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM,socket.IPPROTO_UDP)
        try:
            if sys.platform=='win32':self.sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            self.sock.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,2*1024*1024);self.sock.bind(('',port));self.reader=PacketReader(self.sock);self.sock.setblocking(False)
        except Exception:self.sock.close();raise
        self.thread=threading.Thread(target=self._loop,daemon=True);self.thread.start()
    def add(self,s,interface,index=0):
        with self.lock:
            if s.group in self.meters:raise ValueError('Already monitoring this multicast destination and port.')
            self.sock.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(s.group)+socket.inet_aton(interface));m=Meter(s);self.meters[s.group]=m;self.memberships[s.group]=interface;self.indices[s.group]=index;return m
    def remove(self,group):
        with self.lock:
            self.meters.pop(group,None);interface=self.memberships.pop(group,None);self.indices.pop(group,None)
            if not interface:return
            try:self.sock.setsockopt(socket.IPPROTO_IP,socket.IP_DROP_MEMBERSHIP,socket.inet_aton(group)+socket.inet_aton(interface))
            except OSError:pass
    def _loop(self):
        try:
            while not self.stop.is_set():
                if not select.select([self.sock],[],[],.2)[0]:continue
                try:r=self.reader.read()
                except BlockingIOError:continue
                if r:
                    p,src,dst,idx=r
                    with self.lock:
                        m=self.meters.get(dst);expected=self.indices.get(dst,0)
                    if m and (not expected or idx==expected):m.feed(p,src)
        except (OSError,ValueError) as e:
            if not self.stop.is_set():self.error=str(e)
        finally:self.sock.close()
    def close(self):self.stop.set();self.thread.join(.4);self.sock.close()

class MonitorBank:
    def __init__(self, *, lab_only=False):self.ports={};self.flows={};self.interface=None;self.lab_only=lab_only
    def add(self,s,interface,index=0):
        ip=ipaddress.IPv4Address(interface)
        if s.lab_only!=self.lab_only:raise ValueError('Test and live streams cannot share a monitor bank.')
        if self.lab_only:
            if str(ip)!='127.0.0.1':raise ValueError('Packet lab can only join loopback.')
        elif ip.is_unspecified or ip.is_multicast or ip.is_loopback or ip.is_reserved:raise ValueError('Enter Dante adapter IPv4 address.')
        interface=str(ip);key=(s.group,s.port)
        if key in self.flows:raise ValueError('Stream already monitored.')
        if len(self.flows)>=16 or sum(m.stream.channels for m in self.flows.values())+s.channels>64:raise ValueError('Monitor limit: 16 flows / 64 channels.')
        if s.port==9875:raise ValueError('UDP 9875 is reserved for SAP discovery.')
        created=s.port not in self.ports
        if created:self.ports[s.port]=PortReceiver(s.port,interface)
        try:m=self.ports[s.port].add(s,interface,index)
        except Exception:
            if created:self.ports.pop(s.port).close()
            raise
        self.interface=interface;self.flows[key]=m;return m
    def remove(self,key):
        if key not in self.flows:return
        self.flows.pop(key);p=self.ports[key[1]];p.remove(key[0]);
        if not p.meters:self.ports.pop(key[1]).close()
        if not self.flows:self.interface=None
    def close(self):
        for p in self.ports.values():p.close()
        self.ports.clear();self.flows.clear();self.interface=None
