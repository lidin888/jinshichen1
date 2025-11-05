# msgq Zero-Copy & Buffer Pool Tracker

This document supersedes the separate msgq buffer-pool and zero-copy audit notes.

## Motivation

The msgq transport underpins all EnhancedOpenpilot daemons. Publishing at 100 Hz with heap allocations introduces latency jitter, cache pollution, and fragmentation. A zero-copy ring-buffer publisher with reusable staging buffers is mandatory for predictable control loops.

## Proposed Architecture

1. **Pre-allocate message slabs** in shared memory and reuse them instead of `new char[]` for every publish.
2. **Expose zero-copy handles** so Python publishers/subscribers can read and write straight into the ring buffer.
3. **Maintain compatibility** with the existing `MSGQMessage` API for code paths that still require copies.

## Current Status

| Component | State | Notes |
|-----------|-------|-------|
| C-level zero-copy API (`msgq_msg_send_zerocopy`) | ✅ Exists | Part of the C implementation |
| C++ wrapper (`MSGQMessageZeroCopy`) | 🔴 Missing | Needs to inherit from `Message` and manage borrowed pointers |
| Python bindings | 🔴 Missing | `pymsgq` exposes only copy-based helpers today |
| Memory barriers | ⚠️ Needs review | `recv_zerocopy` path lacks the barrier present in the copy variant |
| Null checks & edge cases | ⚠️ Needs hardening | Audit flagged missing `nullptr` validation and conflated queue mode bugs |

## Action Plan

1. **Implement the C++ wrapper**
   ```cpp
   class MSGQMessageZeroCopy : public Message {
   public:
     void init(char *ref, size_t sz);
     char *getData() override;
     size_t getSize() override;
     void close() override;  // release claim back to queue
   };
   ```
2. **Expose bindings**
   - Extend `pymsgq` with `MessageZeroCopy`, `PubSocket.send_zerocopy`, and context managers to ensure releases.
3. **Add buffer pools**
   - Maintain per-queue freelists sized for burst traffic (e.g., 256 slots @ 10 MB each).
   - Guard with RAII helpers so exceptions do not leak reservations.
4. **Update publishers**
   - Convert high-frequency publishers (`controlsd`, `modeld`, `plannerd`) once the API is stable.
   - Add debug counters to confirm reduced heap churn.

## Testing Checklist

- Unit tests for the new wrapper (C++ + Python) using synthetic queues.
- Stress test at 200 Hz with alternating message sizes to validate ring wrap-around.
- Integration test alongside DMABUF vision traffic to confirm no regressions in VisionIPC.

Open items from the prior audits—including compile blockers called out in the comprehensive optimization report—remain open until the wrapper and bindings are merged.
