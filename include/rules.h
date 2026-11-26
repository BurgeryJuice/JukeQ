#ifndef RULES_H
#define RULES_H

#include "priorityqueue.h"
#include <stdbool.h>
#include <time.h>

#define HISTORY_CAPACITY 128
#define MAX_TRACKED_USERS 128
#define MAX_USER_VOTES_PER_USER 64
#define MAX_ACTION_TIMESTAMPS 32
#define MAX_REASON_LEN 160

typedef enum
{
    RULE_ALLOW = 0,
    RULE_BLOCK_DUPLICATE = 1,
    RULE_BLOCK_COOLDOWN = 2,
    RULE_BLOCK_VOTE_LIMIT = 3,
    RULE_BLOCK_FLIP_SPAM = 4,
    RULE_BLOCK_RATE_LIMIT = 5
} RuleDecision;

typedef struct
{
    int track_id;
    char title[MAX_STR_LEN];
    char artist[MAX_STR_LEN];
    char added_by[MAX_STR_LEN];
    int votes_at_play;
    time_t played_at;
    int play_seq;
} PlayedEntry;

typedef struct
{
    int track_id;
    int direction; /* -1 = down, 0 = none, +1 = up, +2 = super-vote */
    time_t last_changed;
    int flip_count;
} UserTrackVote;

typedef struct
{
    bool active;
    char user_id[MAX_STR_LEN];
    int active_upvotes;
    time_t last_supervote_at;
    bool has_supervoted;

    UserTrackVote track_votes[MAX_USER_VOTES_PER_USER];
    int track_vote_count;

    time_t action_times[MAX_ACTION_TIMESTAMPS];
    int action_count;

    time_t vote_times[MAX_ACTION_TIMESTAMPS];
    int vote_count;
} UserRuleState;

typedef struct
{
    /* Cooldown & replay settings */
    int artist_max_in_window;   /* max songs by same artist in window (e.g., 2) */
    int artist_window_sec;      /* artist window in seconds (e.g., 600 = 10m) */
    int artist_min_songs_apart; /* min songs between same artist (e.g., 2) */

    int guest_max_votes_in_window; /* max guest votes in window (e.g., 3) */
    int guest_vote_window_sec;     /* guest vote window in seconds (e.g., 600 = 10m) */

    int replay_min_songs_apart; /* same song repeat after N songs (e.g., 5) */
    int replay_cooldown_sec;    /* same song repeat after T sec (e.g., 900 = 15m) */
    int crowd_override_votes;   /* starting votes >= threshold overrides replay block (e.g., 5) */

    /* Vote & anti-spam settings */
    int max_active_upvotes_per_user;
    int supervote_cooldown_sec; /* e.g., 600 = every 10 min */
    int supervote_weight;       /* e.g., +3 votes */
    int flip_cooldown_sec;      /* min seconds before reversing vote on same track */
    int burst_max_actions;      /* max actions in burst window */
    int burst_window_sec;       /* burst window in seconds */

    /* Runtime state */
    PlayedEntry history[HISTORY_CAPACITY];
    int history_count;
    int total_played;

    UserRuleState users[MAX_TRACKED_USERS];
    int user_count;
} RulesEngine;

/* Lifecycle & configuration */
RulesEngine *rules_create(void);
void rules_destroy(RulesEngine *re);
void rules_reset(RulesEngine *re);

/* Playback & queue lifecycle hooks */
void rules_on_track_played(RulesEngine *re, const Track *played, time_t now);
void rules_on_track_removed(RulesEngine *re, int track_id);

/* Rule checks & state mutations */
RuleDecision rules_check_and_record_add(RulesEngine *re,
                                        const PriorityQueue *pq,
                                        const Track *candidate,
                                        time_t now,
                                        char *reason_out,
                                        size_t reason_cap);

RuleDecision rules_check_and_apply_vote(RulesEngine *re,
                                        PriorityQueue *pq,
                                        const char *user_id,
                                        int track_id,
                                        int delta,
                                        bool is_supervote,
                                        time_t now,
                                        int *applied_delta_out,
                                        char *reason_out,
                                        size_t reason_cap);

#endif /* RULES_H */