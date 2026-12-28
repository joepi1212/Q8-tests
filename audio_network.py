"""Local IPv4 interface enumeration, no network probes or configuration writes."""
import ctypes, ipaddress, socket, struct, sys

def usable(ip):
    a=ipaddress.IPv4Address(ip)
    return not (a.is_unspecified or a.is_loopback or a.is_multicast or a.is_reserved)

def adapters():
    rows={}
    if sys.platform=='win32':
        # MIB_IPADDRTABLE: DWORD count followed by 24-byte MIB_IPADDRROWs.
        api=ctypes.WinDLL('iphlpapi.dll').GetIpAddrTable
        api.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint32),ctypes.c_int];api.restype=ctypes.c_uint32
        n=ctypes.c_uint32(0);api(None,ctypes.byref(n),0)
        if n.value:
            for _ in range(3):
                buf=ctypes.create_string_buffer(n.value);result=api(buf,ctypes.byref(n),0)
                if result==122:continue
                if result:break
                raw=buf.raw;count=struct.unpack_from('=I',raw)[0]
                for off in range(4,min(len(raw)-23,4+24*count),24):
                    ip=socket.inet_ntoa(raw[off:off+4]);idx=struct.unpack_from('=I',raw,off+4)[0];mask=socket.inet_ntoa(raw[off+8:off+12]);flags=struct.unpack_from('=H',raw,off+22)[0]
                    if usable(ip) and not flags&0x48:rows[ip]=(idx,mask) # disconnected/deleted
                break
    elif sys.platform.startswith('linux'):
        import fcntl
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            for idx,name in socket.if_nameindex():
                try:
                    req=struct.pack('256s',name.encode()[:15]);ip=socket.inet_ntoa(fcntl.ioctl(s,0x8915,req)[20:24]);mask=socket.inet_ntoa(fcntl.ioctl(s,0x891b,req)[20:24])
                    if usable(ip):rows[ip]=(idx,mask)
                except OSError:pass
    try:
        for item in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET,socket.SOCK_DGRAM):
            ip=item[4][0]
            if usable(ip):rows.setdefault(ip,(0,'0.0.0.0'))
    except OSError:pass
    return rows

def route_address(target):
    if not target:return None
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.connect((target,9)) # selects local route, no datagram transmitted
            ip=s.getsockname()[0]
            return ip if usable(ip) else None
    except (OSError,ValueError):return None

def choose_adapter(source, rows, ingress=0, frame=None):
    route=route_address(source)
    candidates=[ip for ip,(idx,mask) in rows.items() if ingress and idx==ingress]
    if not candidates:candidates=list(rows)
    if not candidates:raise ValueError('No usable IPv4 network adapter found.')
    if route in candidates:return route
    matches=[]
    for ip in candidates:
        try:
            net=ipaddress.IPv4Network((ip,rows[ip][1]),strict=False)
            if net.prefixlen and ipaddress.IPv4Address(source) in net:matches.append((net.prefixlen,ip))
        except ValueError:pass
    if matches:return max(matches)[1]
    frame_route=route_address(frame)
    if frame_route in candidates:return frame_route
    if len(candidates)==1:return candidates[0]
    raise ValueError('Cannot identify the audio adapter automatically. Refresh discovery on the Dante network.')
