#ifndef PRIORITYQUEUE_H
#define PRIORITYQUEUE_H

#include <stdbool.h>
#include <stddef.h>
#include <time.h>

#define MAX_STR_LEN 128
#define HASH_TABLE_SIZE 256
typedef struct{
    int track_id;
    char title[MAX_STR_LEN];
    char artist[MAX_STR_LEN];
    char added_by[MAX_STR_LEN];
    int votes;
    time_t added_time;
    double score;

}Track;
typedef struct HashNode {
    int track_id;             // Key
    int heap_index;           // Value: current position in the heap array
    struct HashNode *next;    // Handles hash collisions
} HashNode;
typedef struct {
    HashNode *buckets[HASH_TABLE_SIZE];
} IndexHashMap;
typedef struct{
    Track *heap;
    int size;
    int capacity;
    IndexHashMap map;
    double time_weight;
}PriorityQueue;
PriorityQueue* create_priority_queue(int capacity, double time_weight);
void destroy_priority_queue(PriorityQueue *pq);
bool pqpush(PriorityQueue *pq, Track track);
bool pqpop(PriorityQueue *pq, Track *track);
bool pqpeek(PriorityQueue *pq, Track *track);
bool pq_update_votes(PriorityQueue *pq, int track_id, int vote_delta, time_t now);
void pq_recalculate_scores(PriorityQueue *pq, time_t now);
#endif 