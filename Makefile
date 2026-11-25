CC      = gcc
CFLAGS  = -std=c11 -Wall -Wextra -O2 -Iinclude

.PHONY: all test clean

all: smart_party_queue

smart_party_queue: src/main.c src/priorityqueue.c include/priorityqueue.h
	$(CC) $(CFLAGS) -o $@ src/main.c src/priorityqueue.c

test_pq: tests/test_priority_queue.c src/priorityqueue.c include/priorityqueue.h
	$(CC) $(CFLAGS) -o $@ tests/test_priority_queue.c src/priorityqueue.c

test: test_pq
	./test_pq

clean:
	rm -f smart_party_queue test_pq
