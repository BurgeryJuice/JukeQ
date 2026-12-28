CC      ?= gcc
CFLAGS  ?= -std=c11 -Wall -Wextra -O2 -Iinclude

# Detect Windows so executables get .exe and path checks work cleanly
ifeq ($(OS),Windows_NT)
	EXE_EXT := .exe
	RM      := del /Q /F
	FIXPATH  = $(subst /,\,$1)
else
	EXE_EXT :=
	RM      := rm -f
	FIXPATH  = $1
endif

TARGET_BIN := smart_party_queue$(EXE_EXT)
TEST_PQ    := test_pq$(EXE_EXT)
TEST_RULES := test_rules$(EXE_EXT)

.PHONY: all test clean

all: $(TARGET_BIN)

$(TARGET_BIN): src/main.c src/priorityqueue.c src/rules.c include/priorityqueue.h include/rules.h
	$(CC) $(CFLAGS) -o $(call FIXPATH,$@) $(call FIXPATH,src/main.c src/priorityqueue.c src/rules.c)

$(TEST_PQ): tests/test_priority_queue.c src/priorityqueue.c include/priorityqueue.h
	$(CC) $(CFLAGS) -o $(call FIXPATH,$@) $(call FIXPATH,tests/test_priority_queue.c src/priorityqueue.c)

$(TEST_RULES): tests/test_rules.c src/rules.c src/priorityqueue.c include/rules.h include/priorityqueue.h
	$(CC) $(CFLAGS) -o $(call FIXPATH,$@) $(call FIXPATH,tests/test_rules.c src/rules.c src/priorityqueue.c)

test: $(TEST_PQ) $(TEST_RULES)
	./$(TEST_PQ)
	./$(TEST_RULES)

clean:
	-$(RM) $(call FIXPATH,$(TARGET_BIN) $(TEST_PQ) $(TEST_RULES))