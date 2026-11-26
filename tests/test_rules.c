#include "priorityqueue.h"
#include "rules.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static Track make_track(int id, const char *title, const char *artist,
                        const char *by, int votes, double energy, time_t ts)
{
    Track t;
    memset(&t, 0, sizeof(t));
    t.track_id = id;
    snprintf(t.title, MAX_STR_LEN, "%s", title);
    snprintf(t.artist, MAX_STR_LEN, "%s", artist);
    snprintf(t.added_by, MAX_STR_LEN, "%s", by);
    t.votes = votes;
    t.energy = energy;
    t.added_time = ts;
    return t;
}

static void test_artist_and_replay_rules(void)
{
    printf("[1/3] Testing artist limits, replay window, and crowd override...\n");
    PriorityQueue *pq = pq_create(16, 0.01);
    RulesEngine *re = rules_create();
    char reason[MAX_REASON_LEN];
    time_t t0 = 10000;

    /* Play 2 songs by "Drake" within 10 minutes */
    Track s1 = make_track(1, "Song One", "Drake", "Ana", 2, 0.7, t0);
    assert(rules_check_and_record_add(re, pq, &s1, t0, reason, sizeof reason) == RULE_ALLOW);
    assert(pq_push(pq, s1));
    Track popped;
    assert(pq_pop(pq, &popped));
    rules_on_track_played(re, &popped, t0 + 10);

    Track s2 = make_track(2, "Song Two", "Drake", "Ben", 2, 0.8, t0 + 20);
    assert(rules_check_and_record_add(re, pq, &s2, t0 + 20, reason, sizeof reason) == RULE_ALLOW);
    assert(pq_push(pq, s2));
    assert(pq_pop(pq, &popped));
    rules_on_track_played(re, &popped, t0 + 30);

    /* 3rd song by Drake in 10m must be blocked */
    Track s3 = make_track(3, "Song Three", "Drake", "Cleo", 2, 0.8, t0 + 40);
    assert(rules_check_and_record_add(re, pq, &s3, t0 + 40, reason, sizeof reason) == RULE_BLOCK_COOLDOWN);

    /* Replay Song One with low votes (2 < 5) must be blocked */
    Track replay_low = make_track(10, "Song One", "Drake", "Dev", 2, 0.7, t0 + 50);
    assert(rules_check_and_record_add(re, pq, &replay_low, t0 + 50, reason, sizeof reason) == RULE_BLOCK_COOLDOWN);

    /* Replay Song One after 10m window resets Drake's 10m count, with starting_votes >= 5 */
    Track replay_high = make_track(11, "Song One", "Drake", "Dev", 5, 0.7, t0 + 620);
    assert(rules_check_and_record_add(re, pq, &replay_high, t0 + 620, reason, sizeof reason) == RULE_ALLOW);

    rules_destroy(re);
    pq_destroy(pq);
    printf("      PASSED!\n");
}

static void test_guest_vote_limit_and_supervote(void)
{
    printf("[2/3] Testing guest 3 votes / 10m limit and supervote cooldown...\n");
    PriorityQueue *pq = pq_create(16, 0.01);
    RulesEngine *re = rules_create();
    char reason[MAX_REASON_LEN];
    int applied = 0;
    time_t t0 = 20000;

    for (int id = 100; id < 105; id++)
    {
        Track t = make_track(id, "Track", "Artist", "Host", 1, 0.5, t0);
        assert(rules_check_and_record_add(re, pq, &t, t0, reason, sizeof reason) == RULE_ALLOW);
        assert(pq_push(pq, t));
    }

    assert(rules_check_and_apply_vote(re, pq, "Ana", 100, 1, false, t0 + 1, &applied, reason, sizeof reason) == RULE_ALLOW);
    assert(rules_check_and_apply_vote(re, pq, "Ana", 101, 1, false, t0 + 2, &applied, reason, sizeof reason) == RULE_ALLOW);
    assert(rules_check_and_apply_vote(re, pq, "Ana", 102, 1, false, t0 + 3, &applied, reason, sizeof reason) == RULE_ALLOW);

    /* 4th vote in 10m must be blocked */
    assert(rules_check_and_apply_vote(re, pq, "Ana", 103, 1, false, t0 + 4, &applied, reason, sizeof reason) == RULE_BLOCK_VOTE_LIMIT);

    /* Supervote once every 10m (600s) */
    assert(rules_check_and_apply_vote(re, pq, "Ben", 100, 1, true, t0 + 10, &applied, reason, sizeof reason) == RULE_ALLOW);
    assert(applied == 3);
    assert(rules_check_and_apply_vote(re, pq, "Ben", 101, 1, true, t0 + 20, &applied, reason, sizeof reason) == RULE_BLOCK_VOTE_LIMIT);
    assert(rules_check_and_apply_vote(re, pq, "Ben", 101, 1, true, t0 + 620, &applied, reason, sizeof reason) == RULE_ALLOW);

    rules_destroy(re);
    pq_destroy(pq);
    printf("      PASSED!\n");
}

static void test_vote_release_on_pop_and_remove(void)
{
    printf("[3/3] Testing active upvote slot release when popped or removed...\n");
    PriorityQueue *pq = pq_create(16, 0.01);
    RulesEngine *re = rules_create();
    char reason[MAX_REASON_LEN];
    int applied = 0;
    time_t t0 = 30000;

    re->max_active_upvotes_per_user = 2;
    re->guest_max_votes_in_window = 10;

    Track t1 = make_track(1, "A", "Art1", "Host", 1, 0.5, t0);
    Track t2 = make_track(2, "B", "Art2", "Host", 1, 0.5, t0);
    Track t3 = make_track(3, "C", "Art3", "Host", 1, 0.5, t0);
    assert(pq_push(pq, t1));
    assert(pq_push(pq, t2));
    assert(pq_push(pq, t3));

    assert(rules_check_and_apply_vote(re, pq, "Cleo", 1, 1, false, t0 + 1, &applied, reason, sizeof reason) == RULE_ALLOW);
    assert(rules_check_and_apply_vote(re, pq, "Cleo", 2, 1, false, t0 + 2, &applied, reason, sizeof reason) == RULE_ALLOW);
    assert(rules_check_and_apply_vote(re, pq, "Cleo", 3, 1, false, t0 + 3, &applied, reason, sizeof reason) == RULE_BLOCK_VOTE_LIMIT);

    assert(pq_remove(pq, 2, NULL));
    rules_on_track_removed(re, 2);
    assert(rules_check_and_apply_vote(re, pq, "Cleo", 3, 1, false, t0 + 4, &applied, reason, sizeof reason) == RULE_ALLOW);

    rules_destroy(re);
    pq_destroy(pq);
    printf("      PASSED!\n");
}

int main(void)
{
    printf("=== Running Person 2 Rules Engine Tests ===\n");
    test_artist_and_replay_rules();
    test_guest_vote_limit_and_supervote();
    test_vote_release_on_pop_and_remove();
    printf("=== ALL PERSON 2 TESTS PASSED! ===\n");
    return 0;
}