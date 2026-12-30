"""Receive-only IPv4 ASM RTP PCM metering. No Q8 API or audio transmission."""
from dataclasses import dataclass
import ipaddress, math, re, socket, struct, threading, time, sys

@dataclass(frozen=True)
class Stream:
    group: str
    port: int
    source: str
    pt: int
    bits: int
    channels: int
    rate: int = 48000
    name: str = 'AES67 stream'
    lab_only: bool = False
    def __post_init__(self):
        g=ipaddress.IPv4Address(self.group); s=ipaddress.IPv4Address(self.source)
        if not g.is_multicast or g in ipaddress.IPv4Network('224.0.0.0/24') or g in ipaddress.IPv4Network('232.0.0.0/8'):
            raise ValueError('Use an existing IPv4 ASM multicast stream (not local-control or SSM).')
        if self.lab_only:
            if str(s) != '127.0.0.1' or g not in ipaddress.IPv4Network('239.255.42.0/24'):
                raise ValueError('Packet lab requires loopback and its isolated multicast range.')
        elif s.is_multicast or s.is_unspecified or s.is_loopback or s.is_reserved: raise ValueError('Enter the actual transmitter IPv4 address.')
        if not 1024<=self.port<=65535 or not 96<=self.pt<=127 or self.bits not in (16,24) or not 1<=self.channels<=8 or self.rate!=48000:
            raise ValueError('Supported: RTP dynamic PT 96–127, L16/L24, 48 kHz, 1–8 channels, UDP port 1024–65535.')


def parse_sdp(text, source_override='', *, lab_only=False):
    if len(text)>65536: raise ValueError('SDP too large.')
    lines=[x.strip() for x in text.splitlines() if x.strip()]; media=[i for i,x in enumerate(lines) if x.startswith('m=')]
    if len(media)!=1: raise ValueError('Import a single audio flow SDP (one media section).')
    i=media[0]; m=lines[i].split()
    if len(m)!=4 or m[0]!='m=audio' or m[2]!='RTP/AVP': raise ValueError('Expected one unencrypted RTP/AVP audio payload.')
    if any(x.startswith(('a=crypto:', 'a=key-mgmt:', 'a=group:DUP')) for x in lines): raise ValueError('Encrypted/redundant streams unsupported.')
    conn=[x for x in lines[:i] if x.startswith('c=')]; mc=[x for x in lines[i:] if x.startswith('c=')]; conn=mc or conn
    if len(conn)!=1 or not conn[0].startswith('c=IN IP4 '): raise ValueError('Missing IPv4 multicast connection.')
    group=conn[0].split()[2].split('/')[0]; pt=int(m[3]); match=[re.fullmatch(r'a=rtpmap:'+str(pt)+r' L(16|24)/(\d+)(?:/(\d+))?',x,re.I) for x in lines[i:]]; match=[x for x in match if x]
    if len(match)!=1: raise ValueError('Missing L16/L24 RTP mapping.')
    bits,rate,ch=match[0].groups(); srcs=[x.split() for x in lines if x.startswith('a=source-filter:')]
    source=source_override.strip()
    if srcs:
        if len(srcs)!=1 or len(srcs[0])!=5 or srcs[0][:3]!=['a=source-filter:incl','IN','IP4'] or srcs[0][3]!=group: raise ValueError('Unsupported SDP source filter.')
        if source and source!=srcs[0][4]: raise ValueError('Transmitter address differs from SDP.')
        source=srcs[0][4]
    if not source: raise ValueError('SDP has no source filter; enter transmitter IPv4 address.')
    return Stream(group,int(m[1]),source,pt,int(bits),int(ch or 1),int(rate),next((x[2:][:100] for x in lines if x.startswith('s=')),'AES67 stream'),lab_only=lab_only)


def decode(packet,stream):
    if len(packet)<12 or packet[0]>>6!=2 or packet[1]&127!=stream.pt: raise ValueError('Wrong RTP version/payload type')
    seq,stamp,ssrc=struct.unpack_from('!HII',packet,2); start=12+4*(packet[0]&15); end=len(packet)
    if start>end: raise ValueError('Truncated CSRC')
    if packet[0]&16:
        if start+4>end: raise ValueError('Truncated extension')
        start+=4+4*struct.unpack_from('!H',packet,start+2)[0]
    if packet[0]&32:
        pad=packet[-1]
        if not pad or pad>end-start: raise ValueError('Bad padding')
        end-=pad
    width=stream.bits//8; stride=width*stream.channels
    if end<=start or (end-start)%stride: raise ValueError('Malformed PCM payload')
    samples=(end-start)//stride
    if samples>4800: raise ValueError('Unexpectedly long packet')
    peak=[0]*stream.channels; sums=[0]*stream.channels; clips=[0]*stream.channels; limit=1<<(stream.bits-1)
    if width==2: vals=(v[0] for v in struct.iter_unpack('!h',packet[start:end]))
    else: vals=(int.from_bytes(packet[j:j+3],'big',signed=True) for j in range(start,end,3))
    for n,v in enumerate(vals):
        c=n%stream.channels; peak[c]=max(peak[c],abs(v)); sums[c]+=v*v; clips[c]+=int(v in (-limit,limit-1))
    return seq,ssrc,samples,[v/limit for v in peak],[v/(limit*limit) for v in sums],clips

def db(value): return 20*math.log10(value) if value>0 else -math.inf

class Meter:
    def __init__(self,stream):
        self.stream=stream; self.lock=threading.Lock(); self.last=None; self.seq=None; self.ssrc=None; self.packets=0; self.gaps=0; self.rejected=0; self.peak=[0.]*stream.channels; self.sums=[0.]*stream.channels; self.clips=[0]*stream.channels; self.hold=[0.]*stream.channels; self.count=0
    def feed(self,packet,source,now=None):
        now=time.monotonic() if now is None else now
        if source!=self.stream.source:return False
        try: seq,ssrc,n,p,s,c=decode(packet,self.stream)
        except ValueError:
            with self.lock:self.rejected+=1
            return False
        with self.lock:
            if self.last is not None and now-self.last>2:
                self.seq=self.ssrc=None;self.count=0;self.peak=[0.]*self.stream.channels;self.sums=[0.]*self.stream.channels;self.clips=[0]*self.stream.channels;self.hold=[0.]*self.stream.channels
            if self.ssrc is not None and ssrc!=self.ssrc:self.rejected+=1;return False
            if self.seq is not None:
                diff=(seq-self.seq)&65535
                if diff==0 or diff>=32768:self.rejected+=1;return False
                self.gaps+=diff-1
            self.seq=seq;self.ssrc=ssrc;self.last=now;self.packets+=1;self.count+=n
            self.peak=[max(a,b) for a,b in zip(self.peak,p)]; self.hold=[max(a,b) for a,b in zip(self.hold,p)];self.sums=[a+b for a,b in zip(self.sums,s)];self.clips=[a+b for a,b in zip(self.clips,c)]
        return True
    def sample(self,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            live=self.last is not None and now-self.last<=1
            out={'live':live,'packets':self.packets,'gaps':self.gaps,'rejected':self.rejected,'channels':[]}
            if live and self.count:
                out['channels']=[(db(p),db(math.sqrt(s/self.count)),db(h),c) for p,s,h,c in zip(self.peak,self.sums,self.hold,self.clips)]
            self.count=0;self.peak=[0.]*self.stream.channels;self.sums=[0.]*self.stream.channels;self.clips=[0]*self.stream.channels
            return out
    def reset_hold(self):
        with self.lock:self.hold=[0.]*self.stream.channels

class Receiver:
    def __init__(self,stream,interface):
        ip=ipaddress.IPv4Address(interface)
        if ip.is_unspecified or ip.is_multicast or ip.is_loopback or ip.is_reserved:raise ValueError('Enter your Dante network adapter IPv4 address (not localhost).')
        self.meter=Meter(stream);self.error=None;self.stop_event=threading.Event();self.sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM,socket.IPPROTO_UDP)
        try:
            if sys.platform=='win32':self.sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            self.sock.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,1024*1024)
            self.sock.bind(('',stream.port) if sys.platform=='win32' else (stream.group,stream.port))
            self.sock.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(stream.group)+socket.inet_aton(str(ip)))
            self.sock.settimeout(.2)
        except Exception:self.sock.close();raise
        self.thread=threading.Thread(target=self._loop,daemon=True);self.thread.start()
    def _loop(self):
        try:
            while not self.stop_event.is_set():
                try:p,a=self.sock.recvfrom(65535)
                except socket.timeout:continue
                self.meter.feed(p,a[0])
        except Exception as e:
            if not self.stop_event.is_set():self.error=str(e)
        finally:self.sock.close()
    def close(self):
        self.stop_event.set();self.sock.close();self.thread.join(.35)
