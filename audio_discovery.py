"""Receive-only IPv4 SAP (RFC 2974). Advertisements are not proof of audio."""
from dataclasses import dataclass
import ipaddress, socket, struct, threading, time
from audio_meter import parse_sdp, Stream
from audio_multiflow import PacketReader
import select
SAP_GROUPS=('239.255.255.255','224.2.127.254')
@dataclass(frozen=True)
class Announcement:
    key: tuple
    stream: Stream | None
    source_hint: bool=False
    deleted: bool=False

def parse_sap(packet, *, lab_only=False):
    if not 8<=len(packet)<=65535: raise ValueError('Invalid SAP size')
    flags,auth,ident=struct.unpack_from('!BBH',packet)
    if flags>>5!=1 or flags&0x1b: raise ValueError('Only clear, uncompressed IPv4 SAP supported')
    origin=socket.inet_ntoa(packet[4:8]); key=(origin,ident); offset=8+auth*4
    if lab_only and origin!='127.0.0.1':raise ValueError('Non-loopback SAP origin in packet lab')
    if offset>=len(packet): raise ValueError('Truncated SAP')
    body=packet[offset:]
    if body.startswith(b'application/sdp\0'):body=body[len(b'application/sdp\0'):]
    elif not body.startswith((b'v=',b'o=')):raise ValueError('Not SDP')
    if flags&4:return Announcement(key,None,deleted=True)
    sdp=body.decode('utf-8').strip('\0\r\n'); hint=False
    if not any(l.startswith('a=source-filter:') for l in sdp.splitlines()):
        origins=[l.split() for l in sdp.splitlines() if l.startswith('o=')]
        if len(origins)!=1 or len(origins[0])!=6 or origins[0][3:5]!=['IN','IP4']:raise ValueError('SDP transmitter not specified')
        # Origin is a candidate, not guaranteed to be the media transmitter.
        source=origins[0][5];hint=True
    else:source=''
    return Announcement(key,parse_sdp(sdp,source,lab_only=lab_only),hint)

class Discovery:
    def __init__(self,interfaces, *, lab_only=False, port=9875):
        if lab_only and tuple(interfaces)!=('127.0.0.1',):raise ValueError('Packet lab discovery must use loopback only')
        if not lab_only and port!=9875:raise ValueError('Production SAP uses port 9875')
        self.lab_only=lab_only
        self.sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM,socket.IPPROTO_UDP);self.stop_event=threading.Event();self.lock=threading.Lock();self.items={};self.error=None;self.ignored=0;self.joined=[];self.failures=[]
        try:
            self.sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);self.sock.bind(('',port));self.port=self.sock.getsockname()[1];self.reader=PacketReader(self.sock)
            for interface in interfaces:
                for group in SAP_GROUPS:
                    try:self.sock.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(group)+socket.inet_aton(interface));self.joined.append((group,interface))
                    except OSError as e:self.failures.append(str(e))
            if not self.joined:raise OSError('Could not join SAP discovery on any adapter.')
            self.sock.setblocking(False)
        except Exception:self.sock.close();raise
        self.thread=threading.Thread(target=self._loop,daemon=True);self.thread.start()
    def ingest(self,data,now=None,ingress=0):
        now=time.monotonic() if now is None else now
        try:a=parse_sap(data,lab_only=self.lab_only)
        except (ValueError,UnicodeError,OverflowError,IndexError):
            with self.lock:self.ignored+=1
            return
        with self.lock:
            key=(a.key,ingress)
            if a.deleted:self.items.pop(key,None)
            else:
                if len(self.items)>=256 and key not in self.items:self.items.pop(min(self.items,key=lambda k:self.items[k][1]))
                self.items[key]=(a,now,ingress)
    def _loop(self):
        try:
            while not self.stop_event.is_set():
                if not select.select([self.sock],[],[],.25)[0]:continue
                try:r=self.reader.read()
                except BlockingIOError:continue
                if r:
                    data,src,dst,idx=r
                    if dst in SAP_GROUPS and (not self.lab_only or src=='127.0.0.1'):self.ingest(data,ingress=idx)
        except OSError as e:
            if not self.stop_event.is_set():self.error=str(e)
        finally:self.sock.close()
    def snapshot(self):
        now=time.monotonic()
        with self.lock:
            for k,v in list(self.items.items()):
                if now-v[1]>600:self.items.pop(k,None)
            return sorted(self.items.values(),key=lambda x:(x[0].stream.name.lower(),x[0].stream.group,x[0].stream.port,x[2]))
    def close(self):self.stop_event.set();self.thread.join(.4);self.sock.close()
