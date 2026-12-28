"""Offline audio lab: no sockets, frame requests, routing or audio output.

Synthetic standards-based SAP and DNS-SD fixtures exercise the same parsers
and PCM meter used by live AES67 discovery. They are NOT native Dante traffic.
Recorded Q8 status uses a separate state tracker and never publishes to live feedback.
"""
from functools import lru_cache
import copy
import math
import struct
import socket
from audio_discovery import parse_sap
from dante_discovery import SERVICES, name_bytes, parse_response
from audio_meter import Meter
from embedded_audio import InputAudioStatus
from audio_replay_fixture import AVAILABLE, MUTED_SOURCE

MODES = ('Moving tone', 'Quiet tone', 'Digital silence', 'Clipping', 'Packet dropout', 'Disconnect')
DEMO_SOURCE = '192.0.2.20'  # RFC 5737 documentation address, never contacted
BLOCK_SECONDS = .2
PACKETS_PER_BLOCK = 200
FRAMES_PER_PACKET = 48

def demo_announcement(index):
    group = f'239.69.1.{index+1}'
    sdp = (f'v=0\ns=SIMULATED RX {index*4+1}–{index*4+4}\n'
           f'c=IN IP4 {group}/32\nm=audio 5004 RTP/AVP 98\n'
           f'a=rtpmap:98 L24/48000/4\na=source-filter:incl IN IP4 {group} {DEMO_SOURCE}\n')
    return struct.pack('!BBH', 0x20, 0, index+1) + socket.inet_aton(DEMO_SOURCE) + b'application/sdp\0' + sdp.encode()

def demo_devices():
    """Synthetic PTR response: verify the same discovery parser, not a real device."""
    service = SERVICES[0]
    instance = name_bytes('SIMULATED-Q8-RX.' + service)
    raw = (struct.pack('!6H', 42, 0x8400, 0, 1, 0, 0)
           + name_bytes(service) + struct.pack('!HHIH', 12, 1, 60, len(instance)) + instance)
    return parse_response(raw, 42, service, '127.0.0.1', DEMO_SOURCE)

@lru_cache(maxsize=128)
def pcm_payload(levels, bits=24):
    """One millisecond of 1 kHz sine PCM; clipped amplitudes use saturation."""
    limit = 1 << (bits-1)
    values = []
    for frame in range(FRAMES_PER_PACKET):
        angle = 2*math.pi*frame/FRAMES_PER_PACKET
        for level in levels:
            amplitude = 0 if level is None else 10**(level/20)
            value = max(-limit, min(limit-1, round(limit*amplitude*math.sin(angle))))
            values.append(value.to_bytes(bits//8, 'big', signed=True))
    return b''.join(values)

class OfflineAudioLab:
    def __init__(self):
        self.devices = demo_devices()
        self.streams = tuple(parse_sap(demo_announcement(i)).stream for i in range(2))
        self.meters = [Meter(s) for s in self.streams]
        self.sequence = [0]*len(self.meters)
        self.timestamp = 0
        self.block = 0
        self.now = 0.

    def reset_peaks(self):
        for meter in self.meters:
            meter.reset_hold()

    def step(self, mode='Moving tone'):
        """Advance a deterministic 200ms, independent of GUI or wall clock."""
        if mode not in MODES:
            raise ValueError('Unknown scenario')
        start = self.now
        results = []
        for index, (stream, meter) in enumerate(zip(self.streams, self.meters)):
            if mode == 'Moving tone' or mode == 'Packet dropout':
                levels = tuple(round(-16-3*i+5*math.sin(self.block*.51+(4*index+i)*.8), 1) for i in range(4))
            elif mode == 'Quiet tone':
                levels = (-48., -42., -36., -54.)
            elif mode == 'Digital silence':
                levels = (None,)*4
            elif mode == 'Clipping':
                levels = (3., 1., -12., -18.)
            else:
                levels = (None,)*4
            if mode != 'Disconnect':
                payload = pcm_payload(levels)
                for n in range(PACKETS_PER_BLOCK):
                    seq = self.sequence[index]
                    self.sequence[index] = (seq+1)&65535
                    if mode == 'Packet dropout' and n % 10 == 4:
                        continue
                    packet = struct.pack('!BBHII', 0x80, stream.pt, seq,
                                         (self.timestamp+n*FRAMES_PER_PACKET)&0xffffffff, 100+index) + payload
                    meter.feed(packet, stream.source, start + n*.001)
            else:
                self.sequence[index] = (self.sequence[index]+PACKETS_PER_BLOCK)&65535
            result = meter.sample(start+BLOCK_SECONDS)
            result['stream'] = stream.name
            results.append(result)
        self.now += BLOCK_SECONDS
        self.timestamp += PACKETS_PER_BLOCK*FRAMES_PER_PACKET
        self.block += 1
        return results

def channel_state(value, live):
    if value is None:
        return 'WAITING' if live else 'NO PACKETS'
    if not live:
        return 'NO PACKETS'
    if value[3]:
        return 'CLIP'
    if value[0] == -math.inf:
        return 'SILENT'
    return 'SIGNAL'

class RecordedStatus:
    """Device-isolated replay of two actual recorded Q8 readbacks."""
    def __init__(self):
        self.tracker = InputAudioStatus()
        self.identity = object()

    def replay(self, mode):
        if mode not in ('Available', 'Source muted', 'Restored', 'Stale'):
            raise ValueError('Unknown replay state')
        if mode == 'Stale':
            return self.tracker.update(self.identity, None, False)
        data = MUTED_SOURCE if mode == 'Source muted' else AVAILABLE
        return self.tracker.update(self.identity, copy.deepcopy(data), True)
