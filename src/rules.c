#include "rules.h"
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void set_reason(char *buf, size_t cap, const char *msg)
{
    if (buf && cap > 0)
    {
        snprintf(buf, cap, "%s", msg ? msg : "");
    }
}

static int iequals(const char *a, const char *b)
{
    if (!a || !b)
        return 0;
    while (*a && *b)
    {
        if (tolower((unsigned char)*a) != tolower((unsigned char)*b))
            return 0;
        a++;
        b++;
    }
    return *a == '\0' && *b == '\0';
}

static UserRuleState *get_or_create_user(RulesEngine *re, const char *user_id, bool create)
{
    const char *uid = (user_id && user_id[0] != '\0') ? user_id : "guest";
    for (int i = 0; i < re->user_count; i++)
    {
        if (re->users[i].active && strcmp(re->users[i].user_id, uid) == 0)
        {
            return &re->users[i];
        }
    }
    if (!create || re->user_count >= MAX_TRACKED_USERS)
    {
        return NULL;
    }
    UserRuleState *u = &re->users[re->user_count++];
    memset(u, 0, sizeof(*u));
    u->active = true;
    snprintf(u->user_id, MAX_STR_LEN, "%s", uid);
    return u;
}

static UserTrackVote *get_or_create_track_vote(UserRuleState *u, int track_id, bool create)
{
    for (int i = 0; i < u->track_vote_count; i++)
    {
        if (u->track_votes[i].track_id == track_id)
        {
            return &u->track_votes[i];
        }
    }
    if (!create || u->track_vote_count >= MAX_USER_VOTES_PER_USER)
    {
        return NULL;
    }
    UserTrackVote *tv = &u->track_votes[u->track_vote_count++];
    memset(tv, 0, sizeof(*tv));
    tv->track_id = track_id;
    tv->direction = 0;
    return tv;
}

static bool check_and_record_burst(UserRuleState *u, time_t now, int max_actions, int window_sec)
{
    int kept = 0;
    for (int i = 0; i < u->action_count; i++)
    {
        double age = difftime(now, u->action_times[i]);
        if (age >= 0.0 && age <= (double)window_sec)
        {
            u->action_times[kept++] = u->action_times[i];
        }
    }
    u->action_count = kept;

    if (u->action_count >= max_actions)
    {
        return false;
    }
    if (u->action_count < MAX_ACTION_TIMESTAMPS)
    {
        u->action_times[u->action_count++] = now;
    }
    return true;
}

static bool check_and_record_guest_vote_window(UserRuleState *u, time_t now,
                                               int max_votes, int window_sec)
{
    int kept = 0;
    for (int i = 0; i < u->vote_count; i++)
    {
        double age = difftime(now, u->vote_times[i]);
        if (age >= 0.0 && age <= (double)window_sec)
        {
            u->vote_times[kept++] = u->vote_times[i];
        }
    }
    u->vote_count = kept;

    if (u->vote_count >= max_votes)
    {
        return false;
    }
    if (u->vote_count < MAX_ACTION_TIMESTAMPS)
    {
        u->vote_times[u->vote_count++] = now;
    }
    return true;
}

RulesEngine *rules_create(void)
{
    RulesEngine *re = (RulesEngine *)calloc(1, sizeof(RulesEngine));
    if (!re)
        return NULL;
    rules_reset(re);
    return re;
}

void rules_destroy(RulesEngine *re)
{
    free(re);
}

void rules_reset(RulesEngine *re)
{
    if (!re)
        return;
    memset(re, 0, sizeof(*re));

    /* Artist cooldown: max 2 songs in 10 min (600s) + block back-to-back */
    re->artist_max_in_window = 2;
    re->artist_window_sec = 600;
    re->artist_min_songs_apart = 0;

    /* Guest vote limit: max 3 votes in 10 min (600s), votes only */
    re->guest_max_votes_in_window = 3;
    re->guest_vote_window_sec = 600;

    /* Same song replay: only after 5 songs or 15 min (900s), unless starting_votes >= 5 */
    re->replay_min_songs_apart = 5;
    re->replay_cooldown_sec = 900;
    re->crowd_override_votes = 5;

    re->max_active_upvotes_per_user = 5;
    re->supervote_cooldown_sec = 600; /* supervote every 10 min */
    re->supervote_weight = 3;
    re->flip_cooldown_sec = 10;
    re->burst_max_actions = 5;
    re->burst_window_sec = 15;
}

void rules_on_track_played(RulesEngine *re, const Track *played, time_t now)
{
    if (!re || !played)
        return;

    re->total_played++;
    PlayedEntry entry;
    memset(&entry, 0, sizeof(entry));
    entry.track_id = played->track_id;
    snprintf(entry.title, MAX_STR_LEN, "%s", played->title);
    snprintf(entry.artist, MAX_STR_LEN, "%s", played->artist);
    snprintf(entry.added_by, MAX_STR_LEN, "%s", played->added_by);
    entry.votes_at_play = played->votes;
    entry.played_at = now;
    entry.play_seq = re->total_played;

    if (re->history_count < HISTORY_CAPACITY)
    {
        re->history[re->history_count++] = entry;
    }
    else
    {
        memmove(&re->history[0], &re->history[1],
                sizeof(PlayedEntry) * (size_t)(HISTORY_CAPACITY - 1));
        re->history[HISTORY_CAPACITY - 1] = entry;
    }

    for (int i = 0; i < re->user_count; i++)
    {
        UserRuleState *u = &re->users[i];
        for (int j = 0; j < u->track_vote_count; j++)
        {
            if (u->track_votes[j].track_id == played->track_id &&
                u->track_votes[j].direction > 0 &&
                u->active_upvotes > 0)
            {
                u->active_upvotes--;
                u->track_votes[j].direction = 0;
            }
        }
    }
}

void rules_on_track_removed(RulesEngine *re, int track_id)
{
    if (!re)
        return;
    for (int i = 0; i < re->user_count; i++)
    {
        UserRuleState *u = &re->users[i];
        for (int j = 0; j < u->track_vote_count; j++)
        {
            if (u->track_votes[j].track_id == track_id &&
                u->track_votes[j].direction > 0 &&
                u->active_upvotes > 0)
            {
                u->active_upvotes--;
                u->track_votes[j].direction = 0;
            }
        }
    }
}

RuleDecision rules_check_and_record_add(RulesEngine *re,
                                        const PriorityQueue *pq,
                                        const Track *candidate,
                                        time_t now,
                                        char *reason_out,
                                        size_t reason_cap)
{
    if (!re || !pq || !candidate)
    {
        set_reason(reason_out, reason_cap, "invalid rules state");
        return RULE_BLOCK_DUPLICATE;
    }

    if (pq_contains(pq, candidate->track_id))
    {
        set_reason(reason_out, reason_cap, "track already in queue");
        return RULE_BLOCK_DUPLICATE;
    }

    UserRuleState *user = get_or_create_user(re, candidate->added_by, true);
    if (user && !check_and_record_burst(user, now, re->burst_max_actions, re->burst_window_sec))
    {
        set_reason(reason_out, reason_cap, "rate limit: too many actions in short window");
        return RULE_BLOCK_RATE_LIMIT;
    }

    int artist_recent_count = 0;

    for (int i = re->history_count - 1; i >= 0; i--)
    {
        const PlayedEntry *h = &re->history[i];
        int songs_ago = re->total_played - h->play_seq + 1;
        double sec_ago = difftime(now, h->played_at);
        if (sec_ago < 0.0)
            sec_ago = 0.0;

        if (h->track_id == candidate->track_id ||
            (iequals(h->title, candidate->title) && iequals(h->artist, candidate->artist)))
        {
            bool song_window_ok = (songs_ago > re->replay_min_songs_apart) ||
                                  (sec_ago >= (double)re->replay_cooldown_sec);
            bool crowd_override = (candidate->votes >= re->crowd_override_votes);

            if (!song_window_ok && !crowd_override)
            {
                set_reason(reason_out, reason_cap,
                           "song on cooldown (needs 5 songs, 15m, or 5+ starting votes)");
                return RULE_BLOCK_COOLDOWN;
            }
        }

        if (sec_ago <= (double)re->artist_window_sec && iequals(h->artist, candidate->artist))
        {
            artist_recent_count++;
        }

        if (songs_ago <= re->artist_min_songs_apart && iequals(h->artist, candidate->artist))
        {
            set_reason(reason_out, reason_cap, "artist played too recently");
            return RULE_BLOCK_COOLDOWN;
        }
    }

    if (artist_recent_count >= re->artist_max_in_window)
    {
        set_reason(reason_out, reason_cap, "artist limit (2 songs / 10m) reached");
        return RULE_BLOCK_COOLDOWN;
    }

    set_reason(reason_out, reason_cap, "allowed");
    return RULE_ALLOW;
}

RuleDecision rules_check_and_apply_vote(RulesEngine *re,
                                        PriorityQueue *pq,
                                        const char *user_id,
                                        int track_id,
                                        int delta,
                                        bool is_supervote,
                                        time_t now,
                                        int *applied_delta_out,
                                        char *reason_out,
                                        size_t reason_cap)
{
    if (applied_delta_out)
        *applied_delta_out = 0;
    if (!re || !pq)
    {
        set_reason(reason_out, reason_cap, "invalid rules state");
        return RULE_BLOCK_VOTE_LIMIT;
    }
    if (!pq_contains(pq, track_id))
    {
        set_reason(reason_out, reason_cap, "track not in queue");
        return RULE_BLOCK_VOTE_LIMIT;
    }

    UserRuleState *u = get_or_create_user(re, user_id, true);
    if (!u)
    {
        set_reason(reason_out, reason_cap, "user tracking full");
        return RULE_BLOCK_VOTE_LIMIT;
    }

    if (!check_and_record_burst(u, now, re->burst_max_actions, re->burst_window_sec))
    {
        set_reason(reason_out, reason_cap, "rate limit: too many vote actions");
        return RULE_BLOCK_RATE_LIMIT;
    }

    if (!check_and_record_guest_vote_window(u, now,
                                            re->guest_max_votes_in_window,
                                            re->guest_vote_window_sec))
    {
        set_reason(reason_out, reason_cap, "guest vote limit (max 3 votes in 10m) reached");
        return RULE_BLOCK_VOTE_LIMIT;
    }

    UserTrackVote *tv = get_or_create_track_vote(u, track_id, true);
    if (!tv)
    {
        set_reason(reason_out, reason_cap, "track vote history full");
        return RULE_BLOCK_VOTE_LIMIT;
    }

    if (tv->direction != 0 &&
        ((tv->direction > 0 && delta < 0) || (tv->direction < 0 && delta > 0)))
    {
        double elapsed = difftime(now, tv->last_changed);
        if (elapsed >= 0.0 && elapsed < (double)re->flip_cooldown_sec)
        {
            set_reason(reason_out, reason_cap, "anti-flip cooldown active on track");
            return RULE_BLOCK_FLIP_SPAM;
        }
    }

    if (is_supervote)
    {
        if (u->has_supervoted)
        {
            double since_sv = difftime(now, u->last_supervote_at);
            if (since_sv >= 0.0 && since_sv < (double)re->supervote_cooldown_sec)
            {
                set_reason(reason_out, reason_cap, "supervote available once every 10m");
                return RULE_BLOCK_VOTE_LIMIT;
            }
        }
        int boost = (delta > 0) ? delta * re->supervote_weight : re->supervote_weight;
        if (!pq_update_votes(pq, track_id, boost, now))
        {
            set_reason(reason_out, reason_cap, "failed to apply supervote");
            return RULE_BLOCK_VOTE_LIMIT;
        }
        u->has_supervoted = true;
        u->last_supervote_at = now;
        if (tv->direction <= 0)
        {
            u->active_upvotes++;
        }
        tv->direction = 2;
        tv->last_changed = now;
        if (applied_delta_out)
            *applied_delta_out = boost;
        set_reason(reason_out, reason_cap, "supervote applied");
        return RULE_ALLOW;
    }

    if (delta > 0)
    {
        if (tv->direction > 0)
        {
            set_reason(reason_out, reason_cap, "already upvoted this track");
            return RULE_BLOCK_VOTE_LIMIT;
        }
        if (u->active_upvotes >= re->max_active_upvotes_per_user)
        {
            set_reason(reason_out, reason_cap, "active upvote budget reached");
            return RULE_BLOCK_VOTE_LIMIT;
        }
        if (!pq_update_votes(pq, track_id, delta, now))
        {
            set_reason(reason_out, reason_cap, "failed to apply upvote");
            return RULE_BLOCK_VOTE_LIMIT;
        }
        u->active_upvotes++;
        tv->direction = 1;
        tv->last_changed = now;
        if (applied_delta_out)
            *applied_delta_out = delta;
        set_reason(reason_out, reason_cap, "upvote applied");
        return RULE_ALLOW;
    }
    else if (delta < 0)
    {
        if (tv->direction > 0 && u->active_upvotes > 0)
        {
            u->active_upvotes--;
        }
        if (!pq_update_votes(pq, track_id, delta, now))
        {
            set_reason(reason_out, reason_cap, "failed to apply downvote");
            return RULE_BLOCK_VOTE_LIMIT;
        }
        tv->direction = -1;
        tv->last_changed = now;
        if (applied_delta_out)
            *applied_delta_out = delta;
        set_reason(reason_out, reason_cap, "downvote applied");
        return RULE_ALLOW;
    }

    set_reason(reason_out, reason_cap, "no vote change");
    return RULE_ALLOW;
}