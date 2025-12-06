#include "system/camerad/cameras/camera_common.h"

#include <cassert>
#include <cstdlib>
#include <sstream>
#include <string>
#include <vector>

#include "common/params.h"
#include "common/util.h"

int main(int argc, char *argv[]) {
  // doesn't need RT priority since we're using isolcpus
  std::vector<int> cores = {6};  // default: big core
  if (const char *env = getenv("CAMERAD_CORE_POOL")) {
    cores.clear();
    std::stringstream ss(env);
    std::string item;
    while (std::getline(ss, item, ',')) {
      try {
        cores.push_back(std::stoi(item));
      } catch (...) {
      }
    }
    if (cores.empty()) cores = {6};
  }

  LOGW("camerad: applying core affinity to %s", util::join_vector(cores).c_str());
  int ret = util::set_core_affinity(cores);
  assert(ret == 0 || Params().getBool("IsOffroad")); // failure ok while offroad due to offlining cores

  camerad_thread();
  return 0;
}
