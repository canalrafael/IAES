NAME:=vm_2
ROOT_DIR:=$(realpath .)

.DEFAULT_GOAL := all

wrkdir_demo_imgs := $(ROOT_DIR)/build/$(PLATFORM)
TARGET := $(wrkdir_demo_imgs)/$(NAME).bin

wrkdir_src := $(ROOT_DIR)
bao_demos ?= $(BAO_DEMOS)

buildroot_defcfg := $(BAO_DEMOS)/guests/linux/buildroot/aarch64-ans.config
linux_load_base := 0x80000000

include $(BAO_DEMOS)/guests/linux/make.mk

BUILDROOT_DIR := $(buildroot_src)
CC_ARM := $(BUILDROOT_DIR)/output/host/bin/aarch64-linux-gcc
CUSTOM_OVERLAY := $(ROOT_DIR)/custom_overlay
OVERLAY_DIR := $(CUSTOM_OVERLAY)/root
STAGED_OVERLAY := $(ROOT_DIR)/build/overlay
OVERLAY_STAMP := $(ROOT_DIR)/build/overlay.stamp

CUSTOM_APPS := $(OVERLAY_DIR)/ipc_signal
OVERLAY_FILES := $(shell find $(CUSTOM_OVERLAY) -path $(OVERLAY_DIR)/ans -prune -o -type f -print)

$(OVERLAY_DIR)/ipc_signal: $(OVERLAY_DIR)/ipc_signal.c $(buildroot_defcfg) | $(buildroot_image)
	$(CC_ARM) -O2 $< -o $@

$(OVERLAY_STAMP): $(CUSTOM_APPS) $(OVERLAY_FILES)
	mkdir -p $(STAGED_OVERLAY)
	rsync -a --delete --exclude /root/ans/ --exclude /root/ipc_signal.c $(CUSTOM_OVERLAY)/ $(STAGED_OVERLAY)/
	touch $@

$(BUILDROOT_DIR)/output/images/rootfs.cpio: $(OVERLAY_STAMP) | $(buildroot_image)
	$(MAKE) -C $(BUILDROOT_DIR) BR2_ROOTFS_OVERLAY="$(STAGED_OVERLAY)"

$(buildroot_initrd): $(BUILDROOT_DIR)/output/images/rootfs.cpio
	gzip -k -f $<

all: $(TARGET)

VM2_DTS := $(BAO_DEMOS)/demos/linux+freertos/devicetrees/$(PLATFORM)/linux_vm2.dts

$(eval $(call build-linux, $(TARGET), $(VM2_DTS)))

clean:
	rm -f $(TARGET)
	rm -f $(wrkdir_demo_imgs)/*.dtb
	rm -f $(OVERLAY_DIR)/ipc_signal
	rm -rf $(STAGED_OVERLAY) $(OVERLAY_STAMP)
