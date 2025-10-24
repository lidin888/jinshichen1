#pragma once

#include <string>
#include <vector>

#include "msgq/ipc.h"
#include "msgq/msgq.h"

#define MAX_POLLERS 128

class MSGQContext : public Context {
private:
  void * context = NULL;
public:
  MSGQContext();
  void * getRawContext() {return context;}
  ~MSGQContext();
};

class MSGQMessage : public Message {
private:
  char * data;
  size_t size;
public:
  void init(size_t size);
  void init(char *data, size_t size);
  void takeOwnership(char *data, size_t size);
  size_t getSize(){return size;}
  char * getData(){return data;}
  void close();
  ~MSGQMessage();
};

// Zero-copy message wrapper (points to ring buffer, no ownership)
class MSGQMessageZeroCopy : public Message {
private:
  char * data_ref;  // Points to ring buffer, NOT owned
  size_t size;
  bool valid;
public:
  MSGQMessageZeroCopy() : data_ref(NULL), size(0), valid(false) {}

  // Stub implementations to satisfy abstract base class (should not be called)
  void init(size_t sz) override {
    (void)sz;  // Unused
    throw std::runtime_error("init(size_t) not supported for zero-copy - use init_zerocopy()");
  }

  void init(char *data, size_t sz) override {
    (void)data; (void)sz;  // Unused
    throw std::runtime_error("init(char*, size_t) not supported for zero-copy - use init_zerocopy()");
  }

  void init_zerocopy(char *ref, size_t sz) {
    data_ref = ref;
    size = sz;
    valid = true;
  }

  size_t getSize() override { return size; }
  char * getData() override { return data_ref; }

  void close() override {
    // NO deallocation - data is in ring buffer
    valid = false;
    data_ref = NULL;
    size = 0;
  }

  ~MSGQMessageZeroCopy() { close(); }
};

class MSGQSubSocket : public SubSocket {
private:
  msgq_queue_t * q = NULL;
  int timeout;
public:
  int connect(Context *context, std::string endpoint, std::string address, bool conflate=false, bool check_endpoint=true);
  void setTimeout(int timeout);
  void * getRawSocket() {return (void*)q;}
  Message *receive(bool non_blocking=false);
  Message *receive_zerocopy(bool non_blocking=false);  // Zero-copy variant
  ~MSGQSubSocket();
};

class MSGQPubSocket : public PubSocket {
private:
  msgq_queue_t * q = NULL;
public:
  int connect(Context *context, std::string endpoint, bool check_endpoint=true);
  int sendMessage(Message *message);
  int send(char *data, size_t size);
  int send_zerocopy(const char *data, size_t size);  // Zero-copy variant
  bool all_readers_updated();
  ~MSGQPubSocket();
};

class MSGQPoller : public Poller {
private:
  std::vector<SubSocket*> sockets;
  msgq_pollitem_t polls[MAX_POLLERS];
  size_t num_polls = 0;

public:
  void registerSocket(SubSocket *socket);
  std::vector<SubSocket*> poll(int timeout);
  ~MSGQPoller(){}
};
