#include "priorityqueue.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

// Helper to build a Track struct cleanly
static Track make_track(int id, const char *title, const char *artist,
                        int votes, double energy, time_t added_time) {
    Track t;
    memset(&t, 0, sizeof(Track));
    t.track_id = id;
    snprintf(t.title, MAX_STR_LEN, "%s", title);
    snprintf(t.artist, MAX_STR_LEN, "%s", artist);
    snprintf(t.added_by, MAX_STR_LEN, "guest_%d", id);
    t.votes = votes;
    t.energy = energy;
    t.added_time = added_time;
    return t;
}

// Helper to verify the Max-Heap invariant across the entire array
static void assert_valid_max_heap(const PriorityQueue *pq) {
    for (int i = 0; i < pq->size; i++) {
        int left = 2 * i + 1;
        int right = 2 * i + 2;
        if (left < pq->size) {
            assert(pq->heap[i].score >= pq->heap[left].score);
        }
        if (right < pq->size) {
            assert(pq->heap[i].score >= pq->heap[right].score);
        }
    }
}

static void test_heap_order_and_pop(void) {
    printf("[1/5] Testing basic push, peek, and max-heap pop order...\n");
    time_t t0 = 1000;
    PriorityQueue *pq = pq_create(4, 0.01);
    assert(pq != NULL);

    assert(pq_push(pq, make_track(101, "Chill Beat", "Artist A", 2, 0.5, t0)));
    assert(pq_push(pq, make_track(102, "Party Anthem", "Artist B", 10, 0.8, t0)));
    assert(pq_push(pq, make_track(103, "Mid Groove", "Artist C", 5, 0.6, t0)));
    assert(pq_push(pq, make_track(104, "Deep Cut", "Artist D", 1, 0.4, t0)));
    // Trigger dynamic array resize beyond initial capacity (4)
    assert(pq_push(pq, make_track(105, "Encore Hit", "Artist E", 8, 0.9, t0)));

    // Duplicate ID must be rejected
    assert(!pq_push(pq, make_track(102, "Duplicate", "Artist B", 99, 0.9, t0)));

    assert_valid_max_heap(pq);

    Track top;
    assert(pq_peek(pq, &top));
    assert(top.track_id == 102); // Highest votes (10)

    // Pop all 5 and verify descending vote order: 10 -> 8 -> 5 -> 2 -> 1
    int expected_ids[] = {102, 105, 103, 101, 104};
    for (int i = 0; i < 5; i++) {
        Track popped;
        assert(pq_pop(pq, &popped));
        assert(popped.track_id == expected_ids[i]);
        assert(!pq_contains(pq, popped.track_id)); // Must be removed from Hash Map
        assert_valid_max_heap(pq);
    }

    assert(pq->size == 0);
    assert(!pq_pop(pq, &top)); // Empty queue returns false
    pq_destroy(pq);
    printf("      PASSED!\n");
}

static void test_upvotes_and_index_sync(void) {
    printf("[2/5] Testing O(1) upvotes/downvotes & Hash Map index sync...\n");
    time_t t0 = 2000;
    // Use track_ids that collide in a 256-bucket hash table: 10, 266 (10+256), 522 (10+512)
    PriorityQueue *pq = pq_create(8, 0.01);

    assert(pq_push(pq, make_track(10, "Song Alpha", "Artist 1", 5, 0.5, t0)));
    assert(pq_push(pq, make_track(266, "Song Beta", "Artist 2", 3, 0.5, t0)));
    assert(pq_push(pq, make_track(522, "Song Gamma", "Artist 3", 1, 0.5, t0)));

    // Upvote colliding track 522 by +10 -> should jump from bottom to #1
    assert(pq_update_votes(pq, 522, +10, t0));
    assert_valid_max_heap(pq);

    Track top;
    assert(pq_peek(pq, &top));
    assert(top.track_id == 522);
    assert(top.votes == 11);

    // Downvote track 522 by -9 (down to 2 votes) -> should sink below track 10 (5 votes)
    assert(pq_update_votes(pq, 522, -9, t0));
    assert_valid_max_heap(pq);

    assert(pq_peek(pq, &top));
    assert(top.track_id == 10);

    pq_destroy(pq);
    printf("      PASSED!\n");
}

static void test_vibe_mode_shifts(void) {
    printf("[3/5] Testing Vibe / Energy Mode shifts & explainability text...\n");
    time_t t0 = 3000;
    PriorityQueue *pq = pq_create(8, 0.01);

    // Both have 5 votes, but opposite energy levels
    assert(pq_push(pq, make_track(1, "Acoustic Sunset", "Chill Artist", 5, 0.10, t0)));
    assert(pq_push(pq, make_track(2, "Festival Banger", "Hype DJ", 5, 0.95, t0)));

    Track top;
    // Switch to PEAK HYPE -> Festival Banger (energy 0.95) must take #1
    pq_set_vibe_mode(pq, VIBE_PEAK_HYPE, t0);
    assert_valid_max_heap(pq);
    assert(pq_peek(pq, &top));
    assert(top.track_id == 2);
    assert(strstr(top.rank_reason, "Peak Hype") != NULL);

    // Switch to WIND-DOWN -> Acoustic Sunset (energy 0.10) must overtake #1
    pq_set_vibe_mode(pq, VIBE_WINDDOWN, t0);
    assert_valid_max_heap(pq);
    assert(pq_peek(pq, &top));
    assert(top.track_id == 1);
    assert(strstr(top.rank_reason, "Wind-Down") != NULL);

    printf("      Sample Explainability Output: \"%s\"\n", top.rank_reason);
    pq_destroy(pq);
    printf("      PASSED!\n");
}

static void test_wait_time_aging(void) {
    printf("[4/5] Testing wait-time aging (starvation prevention)...\n");
    time_t t0 = 4000;
    // 0.1 points per second -> waiting 60 seconds adds +6.0 points
    PriorityQueue *pq = pq_create(8, 0.1);

    assert(pq_push(pq, make_track(1, "Early Song", "Artist A", 2, 0.5, t0)));
    assert(pq_push(pq, make_track(2, "Fresh Song", "Artist B", 5, 0.5, t0 + 55)));

    // At t0 + 60: Early Song has waited 60s (+6.0 -> score 9.0), Fresh Song waited 5s (+0.5 -> score 6.5)
    pq_recalculate_scores(pq, t0 + 60);
    assert_valid_max_heap(pq);

    Track top;
    assert(pq_peek(pq, &top));
    assert(top.track_id == 1);

    pq_destroy(pq);
    printf("      PASSED!\n");
}

static void test_arbitrary_remove(void) {
    printf("[5/5] Testing O(log N) middle-of-heap removal...\n");
    time_t t0 = 5000;
    PriorityQueue *pq = pq_create(8, 0.01);

    assert(pq_push(pq, make_track(1, "Track 1", "A", 10, 0.5, t0)));
    assert(pq_push(pq, make_track(2, "Track 2", "B", 7, 0.5, t0)));
    assert(pq_push(pq, make_track(3, "Track 3", "C", 8, 0.5, t0)));
    assert(pq_push(pq, make_track(4, "Track 4", "D", 2, 0.5, t0)));

    Track removed;
    assert(pq_remove(pq, 3, &removed));
    assert(removed.track_id == 3);
    assert(!pq_contains(pq, 3));
    assert(pq->size == 3);
    assert_valid_max_heap(pq);

    // Removing again returns false
    assert(!pq_remove(pq, 3, NULL));

    pq_destroy(pq);
    printf("      PASSED!\n");
}

int main(void) {
    printf("=== Running Person 1 Priority Queue Unit Tests ===\n");
    test_heap_order_and_pop();
    test_upvotes_and_index_sync();
    test_vibe_mode_shifts();
    test_wait_time_aging();
    test_arbitrary_remove();
    printf("=== ALL PERSON 1 TESTS PASSED SUCCESSFULLY! ===\n");
    return 0;
}