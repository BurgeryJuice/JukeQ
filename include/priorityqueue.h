#ifndef PRIORITY_QUEUE_H
#define PRIORITY_QUEUE_H

#include <stdbool.h>
#include <stddef.h>
#include <time.h>

#define MAX_STR_LEN 128
#define HASH_TABLE_SIZE 256

// [NEW 1] Party mood modes for dynamic scoring
typedef enum {
    VIBE_WARMUP = 0,
    VIBE_PEAK_HYPE = 1,
    VIBE_WINDDOWN = 2
} VibeMode;

typedef struct {
    int track_id;
    char title[MAX_STR_LEN];
    char artist[MAX_STR_LEN];
    char added_by[MAX_STR_LEN];

    int votes;
    time_t added_time;
    double energy;                  
    double score;
    char rank_reason[MAX_STR_LEN];  
} Track;

typedef struct HashNode {
    int track_id;                   // Key
    int heap_index;                 // Value: current position in the heap array
    struct HashNode *next;          // Handles hash collisions
} HashNode;

typedef struct {
    HashNode *buckets[HASH_TABLE_SIZE];
} IndexHashMap;

typedef struct {
    Track *heap;
    int size;
    int capacity;
    IndexHashMap map;
    double time_weight;
    VibeMode current_vibe;         
} PriorityQueue;

// --- Lifecycle ---
PriorityQueue *pq_create(int capacity, double time_weight);
void pq_destroy(PriorityQueue *pq);

// --- Core Heap Operations ---
bool pq_push(PriorityQueue *pq, Track track);
bool pq_pop(PriorityQueue *pq, Track *out_track);
bool pq_peek(const PriorityQueue *pq, Track *out_track);

// --- Dynamic Voting, Scoring & Vibe Operations ---
bool pq_update_votes(PriorityQueue *pq, int track_id, int vote_delta, time_t now);
void pq_recalculate_scores(PriorityQueue *pq, time_t now);
void pq_set_vibe_mode(PriorityQueue *pq, VibeMode mode, time_t now); 

// --- Hash-Map Powered Lookups & Removal ---
bool pq_contains(const PriorityQueue *pq, int track_id);             
bool pq_remove(PriorityQueue *pq, int track_id, Track *out_track);   

#endif // PRIORITY_QUEUE_H