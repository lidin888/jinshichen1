# msgq Zero-Copy Implementation Audit

**Date**: 2025-10-24
**Status**: 🚨 CRITICAL ISSUES FOUND
**Priority**: P0 - Must fix before use

---

## Executive Summary

Deep audit of msgq zero-copy implementation reveals **CRITICAL gaps and inconsistencies** that will cause failures in production.

**Severity**: 🔴 BLOCKER - Current implementation is incomplete
**Root Causes**:
1. Missing Python bindings (zero-copy API not exposed)
2. Memory barrier inconsistency in recv_zerocopy
3. No C++ wrapper implementation
4. Missing nullptr validation
5. Conflate mode edge case not handled

---

## 🚨 CRITICAL ISSUE #1: No Python Bindings

### Problem

The zero-copy API is **only in C**, but openpilot uses **Python** for all processes!

**File**: `msgq_repo/msgq/impl_msgq.h` and `impl_msgq.cc`
- Current classes: `MSGQMessage`, `MSGQPubSocket`, `MSGQSubSocket`
- Missing: `MSGQMessageZeroCopy` wrapper

**Impact**:
- Python code **cannot call** `msgq_msg_send_zerocopy()` directly
- Must go through C++ wrapper → Python bindings
- Without bindings, the optimization is **UNUSABLE**

### What's Missing

**C++ Wrapper** (`impl_msgq.h`):
```cpp
class MSGQMessageZeroCopy : public Message {
private:
  char *data_ref;  // Points to ring buffer, NOT owned
  size_t size;
  bool valid;

public:
  MSGQMessageZeroCopy() : data_ref(nullptr), size(0), valid(false) {}

  void init_zerocopy(char *ref, size_t sz) {
    data_ref = ref;
    size = sz;
    valid = true;
  }

  char *getData() override { return data_ref; }
  size_t getSize() override { return size; }

  void close() override {
    // NO deallocation - data is in ring buffer
    valid = false;
    data_ref = nullptr;
  }

  ~MSGQMessageZeroCopy() { close(); }
};
```

**Python Bindings** (`cereal/messaging/__init__.py`):
```python
# Must add zerocopy parameter to PubMaster/SubMaster
class PubMaster:
  def __init__(self, services, use_zerocopy=False):
    self.use_zerocopy = use_zerocopy
    # ...

  def send(self, name, msg):
    if self.use_zerocopy:
      # Call msgq_msg_send_zerocopy() via C++ wrapper
      pass
```

---

## 🚨 CRITICAL ISSUE #2: Memory Barrier Inconsistency

### Problem

**File**: `msgq_repo/msgq/msgq.cc` (line 569-573 in recv_zerocopy)

```cpp
// ZERO-COPY: Point directly to ring buffer (no heap allocation, no memcpy)
msg->data = p + sizeof(int64_t);
msg->size = size;

__sync_synchronize();  // ← WRONG PLACEMENT!
```

**Original recv** (line 483-489):
```cpp
// Copy message
if (msgq_msg_init_size(msg, size) < 0)
  return -1;

__sync_synchronize();  // ← BEFORE memcpy
memcpy(msg->data, p + sizeof(int64_t), size);
__sync_synchronize();  // ← AFTER memcpy
```

### Issue

Zero-copy has **ONE barrier AFTER** pointer assignment, but original has **TWO barriers** (before + after memcpy).

**Why this matters**:
- Memory barrier ensures visibility across cores
- Publisher writes data → barrier → updates write_pointer
- Subscriber reads write_pointer → barrier → reads data
- **Missing barrier BEFORE reading** could cause subscriber to see stale data

### Correct Implementation

```cpp
// ZERO-COPY: Point directly to ring buffer (no heap allocation, no memcpy)
__sync_synchronize();  // ← ADD: Ensure size/data are visible
msg->data = p + sizeof(int64_t);
msg->size = size;
__sync_synchronize();  // ← KEEP: Ensure pointer assignment visible
```

---

## 🚨 CRITICAL ISSUE #3: nullptr Validation Missing

### Problem

**File**: `msgq_repo/msgq/msgq.cc` (line 305 in send_zerocopy)

```cpp
int msgq_msg_send_zerocopy(const char *data, size_t size, msgq_queue_t *q){
  // NO nullptr check for `data` parameter!

  // Later at line 371:
  memcpy(p + sizeof(int64_t), data, size);  // ← SEGFAULT if data == nullptr
}
```

**Original send** has the same issue (inherited bug), but zero-copy should fix it:

```cpp
int msgq_msg_send_zerocopy(const char *data, size_t size, msgq_queue_t *q){
  if (data == nullptr) {
    errno = EINVAL;
    return -1;
  }

  if (size == 0) {
    errno = EINVAL;
    return -1;
  }

  // ... rest of function
}
```

---

## 🚨 CRITICAL ISSUE #4: Conflate Mode Edge Case

### Problem

**File**: `msgq_repo/msgq/msgq.cc` (line 560-567 in recv_zerocopy)

```cpp
// If conflate is true, check if this is the latest message, else start over
if (q->read_conflate){
  if (new_read_pointer != write_pointer){
    // Update read pointer
    PACK64(*q->read_pointers[id], read_cycles, new_read_pointer);
    goto start;  // ← Loops back to read next message
  }
}
```

**Issue**: Zero-copy returns pointer to ring buffer, but in conflate mode we might read **multiple messages** before returning. Each loop back to `start` **invalidates the previous pointer**!

**Scenario**:
1. Message A at offset 100
2. Message B at offset 200 (latest)
3. Conflate mode enabled
4. Recv reads A → pointer = offset 100
5. Checks conflate → not latest → goto start
6. Recv reads B → pointer = offset 200
7. **Returns pointer to B, but A's pointer was already exposed!**

**Solution**: In conflate mode, the loop is **fine** because we only return the **latest** message pointer. But we need to ensure we don't expose intermediate pointers.

**Current code is CORRECT** because we only set `msg->data` **after** the conflate check (line 570), so intermediate pointers are never exposed. ✅

---

## 🚨 CRITICAL ISSUE #5: No Wrapper in impl_msgq.cc

### Problem

**File**: `msgq_repo/msgq/impl_msgq.cc` (line 64-97)

The C++ wrapper `MSGQSubSocket::receive()` calls `msgq_msg_recv()` but there's **NO** corresponding `receive_zerocopy()` method!

**Current**:
```cpp
Message * MSGQSubSocket::receive(bool non_blocking){
  msgq_msg_t msg;

  int rc = msgq_msg_recv(&msg, q);  // ← Calls OLD API

  if (rc > 0){
    r = new MSGQMessage;
    r->takeOwnership(msg.data, msg.size);  // ← Takes ownership of heap data
  }

  return (Message*)r;
}
```

**What's Needed**:
```cpp
Message * MSGQSubSocket::receive_zerocopy(bool non_blocking){
  msgq_msg_t msg;

  int rc = msgq_msg_recv_zerocopy(&msg, q);  // ← Calls NEW API

  if (rc > 0){
    r = new MSGQMessageZeroCopy;  // ← Different class!
    r->init_zerocopy(msg.data, msg.size);  // ← Points to ring buffer
  }

  return (Message*)r;
}
```

**File**: `msgq_repo/msgq/impl_msgq.cc` (line 129-135)

Similar issue with `MSGQPubSocket::send()`:

**Current**:
```cpp
int MSGQPubSocket::send(char *data, size_t size){
  msgq_msg_t msg;
  msg.data = data;
  msg.size = size;

  return msgq_msg_send(&msg, q);  // ← Calls OLD API
}
```

**What's Needed**:
```cpp
int MSGQPubSocket::send_zerocopy(char *data, size_t size){
  return msgq_msg_send_zerocopy(data, size, q);  // ← Direct call to NEW API
}
```

---

## 🚨 CRITICAL ISSUE #6: Python Cereal Bindings Missing

### Problem

**File**: `cereal/messaging/__init__.py`

The Python `PubMaster` and `SubMaster` classes use the C++ wrapper but have **NO** zerocopy parameter!

**Current**:
```python
class PubMaster:
  def __init__(self, services):
    self.sock = {}
    for s in services:
      self.sock[s] = pub_sock(s)  # ← Uses default API

class SubMaster:
  def __init__(self, services, ...):
    self.sock = {}
    for s in services:
      self.sock[s] = sub_sock(s, ...)  # ← Uses default API
```

**What's Needed**:
```python
class PubMaster:
  def __init__(self, services, use_zerocopy=False):
    self.sock = {}
    self.use_zerocopy = use_zerocopy
    for s in services:
      if use_zerocopy:
        self.sock[s] = pub_sock_zerocopy(s)  # ← NEW binding
      else:
        self.sock[s] = pub_sock(s)

  def send(self, name, msg):
    if self.use_zerocopy:
      # Use send_zerocopy method
      self.sock[name].send_zerocopy(msg.to_bytes())
    else:
      self.sock[name].send(msg.to_bytes())
```

---

## 🚨 CRITICAL ISSUE #7: Message Lifetime Documentation

### Problem

Zero-copy messages have **limited lifetime**, but there's **NO runtime tracking**!

**Current**: Just a comment in `msgq.cc`:
```cpp
// WARNING: Message data is valid only until next msgq_msg_recv_zerocopy() call or ring buffer wraparound
```

**Issue**: User might do:
```python
msg1 = sm.recv_zerocopy('carState')
msg2 = sm.recv_zerocopy('controlsState')  # ← msg1 data NOW INVALID!

# User tries to access msg1:
print(msg1.vEgo)  # ← UNDEFINED BEHAVIOR! (points to overwritten data)
```

**Solution**: Add runtime validation

```cpp
struct msgq_msg_t {
  size_t size;
  char * data;
  bool valid;  // ← ADD: Track validity
  uint64_t generation;  // ← ADD: Track which receive cycle this is from
};

// In recv_zerocopy, mark previous message as invalid:
static uint64_t recv_generation = 0;
recv_generation++;

msg->data = p + sizeof(int64_t);
msg->size = size;
msg->valid = true;
msg->generation = recv_generation;

// Before next recv, invalidate old messages:
// (would need to track all outstanding messages - complex!)
```

**Alternative**: Document clearly and rely on user discipline (current approach)

---

## Missing Implementation Checklist

### C++ Layer (impl_msgq)
- [ ] `MSGQMessageZeroCopy` class
- [ ] `MSGQPubSocket::send_zerocopy()` method
- [ ] `MSGQSubSocket::receive_zerocopy()` method
- [ ] Proper lifetime management

### Python Bindings Layer (cereal/messaging)
- [ ] `pub_sock_zerocopy()` binding
- [ ] `sub_sock_zerocopy()` binding
- [ ] `PubMaster(use_zerocopy=True)` support
- [ ] `SubMaster(use_zerocopy=True)` support
- [ ] Python wrapper for zero-copy receive

### Core msgq Layer (FIXES NEEDED)
- [x] `msgq_msg_send_zerocopy()` - Implemented
- [x] `msgq_msg_recv_zerocopy()` - Implemented
- [ ] **FIX**: Add memory barrier before pointer assignment in recv
- [ ] **FIX**: Add nullptr validation in send
- [ ] **ADD**: Runtime validation helpers

---

## Recommended Fixes (Priority Order)

### P0: Critical (Blocking)

1. **Fix memory barrier in recv_zerocopy** (5 minutes)
```cpp
// Line 569, BEFORE msg->data assignment:
__sync_synchronize();  // ADD THIS
msg->data = p + sizeof(int64_t);
msg->size = size;
__sync_synchronize();  // Keep this
```

2. **Add nullptr validation in send_zerocopy** (5 minutes)
```cpp
// Line 305, at start of function:
if (data == nullptr || size == 0) {
  errno = EINVAL;
  return -1;
}
```

3. **Implement C++ wrapper classes** (2-3 hours)
- `MSGQMessageZeroCopy`
- `send_zerocopy()` / `receive_zerocopy()` methods

4. **Add Python bindings** (3-4 hours)
- Expose zero-copy methods to Python
- Update `PubMaster` / `SubMaster` with `use_zerocopy` parameter

### P1: High Priority (Usability)

5. **Add validation helpers** (1-2 hours)
```cpp
bool msgq_msg_is_valid_zerocopy(msgq_msg_t *msg) {
  return msg != nullptr && msg->data != nullptr && msg->size > 0;
}
```

6. **Documentation** (1 hour)
- Add lifetime warnings to Python docstrings
- Add usage examples
- Update README

### P2: Nice to Have (Polish)

7. **Add debug mode** (2-3 hours)
```cpp
#ifdef MSGQ_DEBUG_ZEROCOPY
  // Track outstanding zerocopy messages
  // Poison freed buffers
  // Warn on use-after-free
#endif
```

---

## Testing Requirements

### Unit Tests (C++)
```cpp
void test_zerocopy_send_nullptr() {
  msgq_queue_t q;
  assert(msgq_msg_send_zerocopy(nullptr, 100, &q) == -1);
  assert(errno == EINVAL);
}

void test_zerocopy_recv_invalidation() {
  // Send 2 messages
  msgq_msg_send_zerocopy("msg1", 4, &q);
  msgq_msg_send_zerocopy("msg2", 4, &q);

  // Receive first
  msgq_msg_t msg1;
  msgq_msg_recv_zerocopy(&msg1, &q);
  char *ptr1 = msg1.data;

  // Receive second
  msgq_msg_t msg2;
  msgq_msg_recv_zerocopy(&msg2, &q);

  // Verify msg1 pointer is different from msg2
  assert(msg1.data != msg2.data);
}
```

### Integration Tests (Python)
```python
def test_zerocopy_python_api():
  pm = PubMaster(['test'], use_zerocopy=True)
  sm = SubMaster(['test'], zerocopy=True)

  # Send message
  msg = messaging.new_message('test')
  pm.send('test', msg)

  # Receive message
  sm.update(0)
  assert sm.valid['test']

  # Verify we can access data
  data = sm['test']
  assert data is not None
```

---

## Impact of Fixes

### Without Fixes (Current State)
- ❌ API exists but **UNUSABLE** from Python
- ❌ Potential memory corruption from barrier issue
- ❌ Potential segfault from nullptr
- ❌ No way to migrate existing code

### With Fixes
- ✅ Full Python API available
- ✅ Memory-safe implementation
- ✅ Gradual migration path (controlled by `use_zerocopy` flag)
- ✅ Production-ready optimization

---

## Conclusion

**Current Status**: Implementation is **50% complete**
- ✅ Core C functions implemented
- ❌ C++ wrapper missing
- ❌ Python bindings missing
- ❌ Critical bugs present

**Required Work**: ~8-10 hours to complete
- P0 fixes: 30 minutes
- C++ wrapper: 2-3 hours
- Python bindings: 3-4 hours
- Testing: 2-3 hours

**Recommendation**: **DO NOT USE** current implementation in production until P0 fixes and bindings are complete.

**Next Steps**:
1. Apply P0 fixes immediately
2. Implement C++ wrapper
3. Add Python bindings
4. Write comprehensive tests
5. Migrate one process (controlsd) as proof-of-concept
