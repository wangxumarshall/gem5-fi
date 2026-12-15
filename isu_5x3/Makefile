CROSS ?= aarch64-linux-gnu-
CC := $(CROSS)gcc
CFLAGS := -nostdlib -static -march=armv8-a+simd -O2 -Wl,-e,_start
SRC := src
OUT := build
W := 01 02 03 04
C := 1 2 3 4 5
TARGETS := $(foreach w,$(W),$(foreach c,$(C),$(OUT)/w$(w)_c0$(c).elf))
all: $(TARGETS)
define RULE
$(OUT)/w$(1)_c0$(2).elf: $(SRC)/w$(1).S
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -DCTX=$(2) $$< -o $$@
endef
$(foreach w,$(W),$(foreach c,$(C),$(eval $(call RULE,$(w),$(c)))))
clean:
	rm -f $(OUT)/*.elf
