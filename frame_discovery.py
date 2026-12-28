"""Bounded, read-only Q8 discovery. Never connects or arms a frame."""
import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Event
from audio_network import adapters
from q8_core import Device, select_device

LOCAL_HOST='127.0.0.1'
LOCAL_LABEL='Local Machine (127.0.0.1)'
MAX_NETWORKS=4
MAX_PROBES=32

def local_address(value):
    try:
        a=ipaddress.IPv4Address(value)
        return a if (a.is_private or a.is_link_local) and not (a.is_loopback or a.is_unspecified or a.is_multicast or a.is_reserved) else None
    except (ValueError,TypeError):return None

def candidate_hosts(rows):
    """Only directly attached subnets; cap broad networks at the local /24."""
    own=set(rows); networks=set(); limited=False
    for ip,(_,mask) in rows.items():
        if not local_address(ip):continue
        try:n=ipaddress.IPv4Network((ip,mask),strict=False)
        except ValueError:continue
        if n.prefixlen==0:continue  # unknown mask, do not guess a subnet
        if n.prefixlen<24:
            n=ipaddress.IPv4Network((ip,24),strict=False);limited=True
        networks.add(n)
    ordered=sorted(networks,key=lambda n:(n.network_address,n.prefixlen))
    limited=limited or len(ordered)>MAX_NETWORKS
    hosts={str(a) for n in ordered[:MAX_NETWORKS] for a in n.hosts() if local_address(a) and str(a) not in own}
    return sorted(hosts,key=ipaddress.IPv4Address),limited

def valid_port(row):
    for p in row.get('protocols') or []:
        if isinstance(p,dict) and p.get('linkType')=='http':
            try:
                if 1<=int(p.get('port'))<=65535:return True
            except (TypeError,ValueError):pass
    return False

def physical_row(row,host):
    return (isinstance(row,dict) and bool(row.get('SN')) and not str(row['SN']).startswith('virtual') and str(row.get('modelId'))=='29974' and str(row.get('ip'))==host and valid_port(row))

@dataclass(frozen=True)
class Frame:
    host:str
    serial:str
    name:str
    @property
    def label(self):return f'{self.name} ({self.host})'

@dataclass(frozen=True)
class Scan:
    frames:tuple
    limited:bool=False

def port_open(host):
    try:
        with socket.create_connection((host,19998),timeout=.30):return True
    except OSError:return False

def registry(host):
    try:return Device().discover(host)
    except Exception:return []

def discover_frames(stop=None,*,get_adapters=adapters,check_port=port_open,read_registry=registry):
    stop=stop or Event()
    rows=get_adapters(); own=set(rows)|{LOCAL_HOST}
    hosts,limited=candidate_hosts(rows)
    # PixelFlow may already know a frame on a larger attached subnet.
    local=read_registry(LOCAL_HOST) if not stop.is_set() and check_port(LOCAL_HOST) else []
    hinted=[]
    for d in local:
        if not isinstance(d,dict):continue
        ip=str(d.get('ip',''))
        if ip in own or not local_address(ip) or not physical_row(d,ip):continue
        # Trust the registry only as a hint; independently check the address.
        # Keep even these hints on a directly attached network.
        for addr,(_,mask) in rows.items():
            try:
                n=ipaddress.IPv4Network((addr,mask),strict=False)
                if n.prefixlen and ipaddress.IPv4Address(ip) in n:hinted.append(ip);break
            except ValueError:pass
    targets=list(dict.fromkeys(hinted+hosts))
    def check(ip):return ip if not stop.is_set() and check_port(ip) else None
    with ThreadPoolExecutor(max_workers=24) as pool:
        open_hosts=[ip for ip in pool.map(check,targets) if ip]
    limited=limited or len(open_hosts)>MAX_PROBES
    def verify(ip):
        if stop.is_set():return None
        found=[r for r in read_registry(ip) if physical_row(r,ip)]
        if len(found)!=1:return None
        r=found[0];name=' '.join(str(r.get('deviceName') or 'Q8').split())[:80] or 'Q8'
        return Frame(ip,str(r['SN']),name)
    with ThreadPoolExecutor(max_workers=8) as pool:
        frames=[f for f in pool.map(verify,open_hosts[:MAX_PROBES]) if f]
    return Scan(tuple(sorted(frames,key=lambda f:ipaddress.IPv4Address(f.host))),limited)

def connection_target(text, choices):
    value=text.strip()
    if value==LOCAL_LABEL:return LOCAL_HOST,None
    if value in choices:
        f=choices[value];return f.host,f.serial
    return value,None

def selected_device(rows,host,expected_serial=None):
    if expected_serial:
        matches=[r for r in rows if physical_row(r,host) and str(r['SN'])==expected_serial]
        if len(matches)!=1:raise ValueError('Discovered frame identity changed or is unavailable. Scan again before connecting.')
        return matches[0]
    if host==LOCAL_HOST:
        virtual=[r for r in rows if str(r.get('SN','')).startswith('virtual')]
        if len(virtual)==1:return virtual[0]
        if len(virtual)>1:
            exact=[r for r in virtual if r.get('ip')==LOCAL_HOST]
            if len(exact)==1:return exact[0]
            raise ValueError('Multiple local simulators found. Close unused simulators and retry.')
        raise ValueError('No local simulator found. Start PixelFlow simulator or select a physical Q8.')
    return select_device(rows,host)
