#include "priorityqueue.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static unsigned int hash_id(int track_id) {
    return (unsigned int)track_id % HASH_TABLE_SIZE;
}

static void map_put(IndexHashMap *map, int track_id, int heap_index) {
    unsigned int bucket = hash_id(track_id);
    HashNode *curr = map->buckets[bucket];

    // Walk the bucket's linked list to see if track_id already exists
    while (curr != NULL) {
        if (curr->track_id == track_id) {
            curr->heap_index = heap_index;
            return;
        }
        curr = curr->next;
    }
    HashNode *new_node = (HashNode *)malloc(sizeof(HashNode));
        if (!new_node) return;

        new_node->track_id = track_id;
        new_node->heap_index = heap_index;
        new_node->next = map->buckets[bucket];
        map->buckets[bucket] = new_node;
}
static int map_get(const IndexHashMap *map, int track_id) {
    unsigned int bucket = hash_id(track_id);
    HashNode *curr = map->buckets[bucket];

    while (curr != NULL) {
        if (curr->track_id == track_id) {
            return curr->heap_index;
        }
        curr = curr->next;
    }
    return -1; // Not in queue
}
static void map_remove(IndexHashMap *map, int track_id) {
    unsigned int bucket = hash_id(track_id);
    HashNode *curr = map->buckets[bucket];
    HashNode *prev = NULL;

    while (curr != NULL) {
        if (curr->track_id == track_id) {
            if (prev == NULL) {
                map->buckets[bucket] = curr->next; // Removing head of list
            } else {
                prev->next = curr->next;          
            }
            free(curr);
            return;
        }
        prev = curr;
        curr = curr->next;
    }
}
static void map_clear(IndexHashMap *map) {
    for (int i = 0; i < HASH_TABLE_SIZE; i++) {
        HashNode *curr = map->buckets[i];
        while (curr != NULL) {
            HashNode *temp = curr;
            curr = curr->next;
            free(temp);
        }
        map->buckets[i] = NULL;
    }
}
static void compute_score(Track *t, VibeMode mode, double time_weight, time_t now) {
    double wait_seconds = difftime(now, t->added_time);
    if (wait_seconds < 0) wait_seconds = 0;

    double wait_bonus = wait_seconds * time_weight;
    double vibe_bonus = 0.0;
    const char *vibe_label = "Warm-Up";

    if (mode == VIBE_PEAK_HYPE) {
        // High-energy tracks (energy near 1.0) get up to +3.0 boost
        vibe_bonus = t->energy * 3.0;
        vibe_label = "Peak Hype";
    } else if (mode == VIBE_WINDDOWN) {
        // Chill tracks (energy near 0.0) get up to +3.0 boost
        vibe_bonus = (1.0 - t->energy) * 3.0;
        vibe_label = "Wind-Down";
    } else {
        // Warm-Up gives a gentle +1.0 boost to mid-tempo tracks
        vibe_bonus = 1.0;
    }

    t->score = (double)t->votes + wait_bonus + vibe_bonus;

    // Populate "Why Is This Next?" text for Person 3's live UI
    int wait_mins = (int)(wait_seconds / 60);
    snprintf(t->rank_reason, MAX_STR_LEN,
             "Score %.1f (%d votes, +%dm wait, %s +%.1f)",
             t->score, t->votes, wait_mins, vibe_label, vibe_bonus);
}
static void pq_swap(PriorityQueue *pq, int i, int j) {
    if (i == j) return;

    Track temp = pq->heap[i];
    pq->heap[i] = pq->heap[j];
    pq->heap[j] = temp;

    
    map_put(&pq->map, pq->heap[i].track_id, i);
    map_put(&pq->map, pq->heap[j].track_id, j);
}
static void sift_up(PriorityQueue *pq, int index) {
    while (index > 0) {
        int parent = (index - 1) / 2;
        if (pq->heap[index].score > pq->heap[parent].score) {
            pq_swap(pq, index, parent);
            index = parent;
        } else {
            break;
        }
    }
}
static void sift_down(PriorityQueue *pq, int index) {
    while (true) {
        int largest = index;
        int left = 2 * index + 1;
        int right = 2 * index + 2;

        if (left < pq->size && pq->heap[left].score > pq->heap[largest].score) {
            largest = left;
        }
        if (right < pq->size && pq->heap[right].score > pq->heap[largest].score) {
            largest = right;
        }

        if (largest != index) {
            pq_swap(pq, index, largest);
            index = largest;
        } else {
            break;
        }
    }
}
static void heapify_all(PriorityQueue *pq) {
    for (int i = (pq->size / 2) - 1; i >= 0; i--) {
        sift_down(pq, i);
    }
}
PriorityQueue *pq_create(int capacity, double time_weight) {
    if (capacity <= 0) capacity = 16;

    PriorityQueue *pq = (PriorityQueue *)malloc(sizeof(PriorityQueue));
    if (!pq) return NULL;

    pq->heap = (Track *)malloc(sizeof(Track) * (size_t)capacity);
    if (!pq->heap) {
        free(pq);
        return NULL;
    }

    pq->size = 0;
    pq->capacity = capacity;
    pq->time_weight = time_weight;
    pq->current_vibe = VIBE_WARMUP;

    // Initialize all Hash Map buckets to NULL
    for (int i = 0; i < HASH_TABLE_SIZE; i++) {
        pq->map.buckets[i] = NULL;
    }

    return pq;
}

void pq_destroy(PriorityQueue *pq) {
    if (!pq) return;
    map_clear(&pq->map);
    free(pq->heap);
    free(pq);
}

bool pq_contains(const PriorityQueue *pq, int track_id) {
    if (!pq) return false;
    return map_get(&pq->map, track_id) != -1;
}

bool pq_push(PriorityQueue *pq, Track track) {
    if (!pq) return false;

    // Prevent duplicate track_ids in the heap
    if (pq_contains(pq, track.track_id)) {
        return false;
    }

    // Dynamically double capacity if full (amortized O(1))
    if (pq->size == pq->capacity) {
        int new_cap = pq->capacity * 2;
        Track *resized = (Track *)realloc(pq->heap, sizeof(Track) * (size_t)new_cap);
        if (!resized) return false;
        pq->heap = resized;
        pq->capacity = new_cap;
    }

    // Compute initial score at insertion time
    compute_score(&track, pq->current_vibe, pq->time_weight, track.added_time);

    // Place at the bottom of the heap tree, register in Hash Map, and bubble up
    int idx = pq->size;
    pq->heap[idx] = track;
    map_put(&pq->map, track.track_id, idx);
    pq->size++;

    sift_up(pq, idx);
    return true;
}

bool pq_pop(PriorityQueue *pq, Track *out_track) {
    if (!pq || pq->size == 0) return false;

    if (out_track) {
        *out_track = pq->heap[0];
    }

    // Remove the winning root track from the Hash Map
    map_remove(&pq->map, pq->heap[0].track_id);
    pq->size--;

    // Move the last element in the heap to index 0 and sift down
    if (pq->size > 0) {
        pq->heap[0] = pq->heap[pq->size];
        map_put(&pq->map, pq->heap[0].track_id, 0);
        sift_down(pq, 0);
    }

    return true;
}

bool pq_peek(const PriorityQueue *pq, Track *out_track) {
    if (!pq || pq->size == 0) return false;
    if (out_track) {
        *out_track = pq->heap[0];
    }
    return true;
}

bool pq_update_votes(PriorityQueue *pq, int track_id, int vote_delta, time_t now) {
    if (!pq) return false;

    // O(1) lookup via IndexHashMap
    int idx = map_get(&pq->map, track_id);
    if (idx == -1) return false;

    double old_score = pq->heap[idx].score;
    pq->heap[idx].votes += vote_delta;
    compute_score(&pq->heap[idx], pq->current_vibe, pq->time_weight, now);

    // Restore heap property in O(log N) based on score direction
    if (pq->heap[idx].score > old_score) {
        sift_up(pq, idx);
    } else if (pq->heap[idx].score < old_score) {
        sift_down(pq, idx);
    }

    return true;
}

void pq_recalculate_scores(PriorityQueue *pq, time_t now) {
    if (!pq || pq->size == 0) return;

    for (int i = 0; i < pq->size; i++) {
        compute_score(&pq->heap[i], pq->current_vibe, pq->time_weight, now);
    }
    heapify_all(pq); // O(N) Floyd's build-heap
}

void pq_set_vibe_mode(PriorityQueue *pq, VibeMode mode, time_t now) {
    if (!pq) return;
    pq->current_vibe = mode;
    pq_recalculate_scores(pq, now);
}

bool pq_remove(PriorityQueue *pq, int track_id, Track *out_track) {
    if (!pq) return false;

    int idx = map_get(&pq->map, track_id);
    if (idx == -1) return false;

    if (out_track) {
        *out_track = pq->heap[idx];
    }

    map_remove(&pq->map, track_id);
    pq->size--;

    // If we didn't just remove the very last element, plug the hole and re-balance
    if (idx < pq->size) {
        double old_score = pq->heap[idx].score;
        pq->heap[idx] = pq->heap[pq->size];
        map_put(&pq->map, pq->heap[idx].track_id, idx);

        if (pq->heap[idx].score > old_score) {
            sift_up(pq, idx);
        } else {
            sift_down(pq, idx);
        }
    }

    return true;
}