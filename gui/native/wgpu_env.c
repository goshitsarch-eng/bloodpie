// Asks wgpu-native to read its WGPU_* environment variables, which it only does
// when the instance is created with WGPUInstanceFlag_WithEnv. Among them,
// WGPU_ALLOW_UNDERLYING_NONCOMPLIANT_ADAPTER=1 lets it use a GPU whose Vulkan
// driver reports no conformance version.
// This definition stands in front of the one in libwgpu_native.so and passes
// the call on. It is built only where the window itself is (UI_LINUX_HAS_WGPU).
#define _GNU_SOURCE
#if UI_LINUX_HAS_WGPU
#include <dlfcn.h>
#include <webgpu/webgpu.h>
#include <webgpu/wgpu.h>

WGPUInstance wgpuCreateInstance(const WGPUInstanceDescriptor *desc) {
    static WGPUInstance (*real)(const WGPUInstanceDescriptor *);
    if (!real) real = (WGPUInstance (*)(const WGPUInstanceDescriptor *))dlsym(RTLD_NEXT, "wgpuCreateInstance");
    if (!real) return 0;
    WGPUInstanceExtras extras = {0};
    extras.chain.sType = (WGPUSType)WGPUSType_InstanceExtras;
    extras.flags = WGPUInstanceFlag_WithEnv;
    WGPUInstanceDescriptor copy = WGPU_INSTANCE_DESCRIPTOR_INIT;
    if (desc) copy = *desc;
    extras.chain.next = copy.nextInChain;
    copy.nextInChain = &extras.chain;
    return real(&copy);
}
#else
typedef int bloodpie_wgpu_env_unused;
#endif
