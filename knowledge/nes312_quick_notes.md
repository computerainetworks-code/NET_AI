# NES 312: Computer Networks — Starter Reference Notes

## 1. Protocol Layers and Delay (Chapter 1 — Kurose & Ross)
- Five-layer Internet protocol stack: Application, Transport, Network, Link, Physical.
- Four sources of packet delay at a router:
  - Nodal processing delay ($d_{proc}$): checking bit errors, determining output link.
  - Queuing delay ($d_{queue}$): waiting in output buffer; depends on traffic intensity $La/R$.
  - Transmission delay ($d_{trans} = L / R$): time to push all $L$ bits onto the wire at rate $R$ bps.
  - Propagation delay ($d_{prop} = d / s$): time for a bit to travel distance $d$ at link speed $s$ (approx. $2 \times 10^8$ m/s in copper/fiber).
- Total nodal delay: $d_{nodal} = d_{proc} + d_{queue} + d_{trans} + d_{prop}$.

## 2. Transport Layer (Chapter 3 — Kurose & Ross; Chapter 6 — Tanenbaum)
- UDP: connectionless, minimal 8-byte header, Internet checksum (16-bit one's complement sum).
- TCP: connection-oriented (3-way handshake: SYN, SYN-ACK, ACK), reliable byte stream, flow control (rwnd), congestion control (cwnd, AIMD, slow start).
- Sliding window utilization (Go-Back-N / Selective Repeat):
  - Bandwidth-Delay Product (BDP) = $R \times RTT$.
  - Utilization $U = \frac{W \cdot L / R}{RTT + L / R}$ (capped at 1.0).

## 3. Network Layer & Routing (Chapter 4 & 5 — Kurose & Ross; Chapter 5 — Tanenbaum)
- IPv4 CIDR notation `a.b.c.d/p`: $p$-bit network prefix, $32 - p$ host bits, $2^{32-p} - 2$ usable host addresses (for $p \le 30$).
- Link-State routing (OSPF) uses Dijkstra's algorithm with global topology knowledge.
- Distance-Vector routing (RIP) uses the Bellman-Ford equation $D_x(y) = \min_v \{ c(x,v) + D_v(y) \}$.

## 4. Link Layer Error Detection (Chapter 6 — Kurose & Ross; Chapter 3 — Tanenbaum)
- Cyclic Redundancy Check (CRC): appends $r$ CRC bits to $D$-bit data using a $(r+1)$-bit generator polynomial $G$ so that $\langle D, R \rangle \bmod_2 G = 0$.
