
#include <cstdint>
#include "edge/edge_call.h"
#include "host/keystone.h"

using namespace Keystone;

int main(int argc, char **argv) {
  if (argc != 4) return 1;
  Enclave enclave;
  Params params;

  params.setFreeMemSize(1024 * 1024);
  params.setUntrustedSize(1024 * 1024);

  if (enclave.init(argv[1], argv[2], argv[3], params) != Error::Success) return 1;

  enclave.registerOcallDispatch(incoming_call_dispatch);
  edge_call_init_internals(
      (uintptr_t)enclave.getSharedBuffer(), enclave.getSharedBufferSize());

  uintptr_t result = 0;
  if (enclave.run(&result) != Error::Success) return 1;
  return result == 0 ? 0 : 1;
}
