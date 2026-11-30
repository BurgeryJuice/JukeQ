/*
 * smart_party_queue - command-line driver for the JukeQ priority queue + rules engine.
 */
#include "priorityqueue.h"
#include "rules.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define LINE_MAX_LEN 1024
#define MAX_FIELDS 8

static int split_tabs(char *line, char *fields[], int max_fields)
{
    int n = 0;
    char *p = line;
    while (n < max_fields)
    {
        fields[n++] = p;
        char *tab = strchr(p, '\t');
        if (!tab)
            break;
        *tab = '\0';
        p = tab + 1;
    }
    return n;
}

static void print_track(const char *tag, int rank, const Track *t)
{
    if (rank >= 0)
        printf("%s\t%d\t", tag, rank);
    else
        printf("%s\t", tag);
    printf("%d\t%s\t%s\t%s\t%d\t%.2f\t%.2f\t%s\n",
           t->track_id, t->title, t->artist, t->added_by,
           t->votes, t->energy, t->score, t->rank_reason);
}

int main(void)
{
    PriorityQueue *pq = pq_create(16, 0.01);
    RulesEngine *re = rules_create();
    if (!pq || !re)
    {
        printf("ERR\tout of memory\n");
        rules_destroy(re);
        pq_destroy(pq);
        return 1;
    }

    time_t now = time(NULL);
    char line[LINE_MAX_LEN];

    while (fgets(line, sizeof line, stdin))
    {
        line[strcspn(line, "\r\n")] = '\0';
        if (line[0] == '\0')
            continue;

        char *f[MAX_FIELDS];
        int n = split_tabs(line, f, MAX_FIELDS);
        const char *cmd = f[0];

        if (strcmp(cmd, "INIT") == 0 && n >= 3)
        {
            pq_destroy(pq);
            pq = pq_create(atoi(f[1]), atof(f[2]));
            rules_reset(re);
            if (!pq)
            {
                printf("ERR\tout of memory\n");
                rules_destroy(re);
                return 1;
            }
        }
        else if (strcmp(cmd, "AT") == 0 && n >= 2)
        {
            now = (time_t)atoll(f[1]);
        }
        else if (strcmp(cmd, "ADD") == 0 && n >= 7)
        {
            Track t;
            memset(&t, 0, sizeof t);
            t.track_id = atoi(f[1]);
            snprintf(t.title, MAX_STR_LEN, "%s", f[2]);
            snprintf(t.artist, MAX_STR_LEN, "%s", f[3]);
            snprintf(t.added_by, MAX_STR_LEN, "%s", f[4]);
            t.votes = atoi(f[5]);
            if (t.votes < 0)
                t.votes = 0;
            if (t.votes > 2)
                t.votes = 2;
            t.energy = atof(f[6]);
            if (t.energy < 0.0)
                t.energy = 0.0;
            if (t.energy > 1.0)
                t.energy = 1.0;
            t.added_time = now;

            char reason[MAX_REASON_LEN];
            RuleDecision dec = rules_check_and_record_add(re, pq, &t, now,
                                                          reason, sizeof reason);
            if (dec != RULE_ALLOW)
            {
                printf("ERR\t%s\n", reason);
            }
            else if (pq_push(pq, t))
            {
                printf("OK\tadded %d\n", t.track_id);
            }
            else
            {
                printf("ERR\tcould not add %d (duplicate id?)\n", t.track_id);
            }
        }
        else if (strcmp(cmd, "VOTE") == 0 && n >= 3)
        {
            int id = atoi(f[1]);
            int delta = atoi(f[2]);
            const char *voter = (n >= 4 && f[3][0] != '\0') ? f[3] : "guest";
            bool is_super = (n >= 5 && (strcmp(f[4], "1") == 0 || strcmp(f[4], "super") == 0));

            char reason[MAX_REASON_LEN];
            int applied = 0;
            RuleDecision dec = rules_check_and_apply_vote(re, pq, voter, id, delta,
                                                          is_super, now, &applied,
                                                          reason, sizeof reason);
            if (dec == RULE_ALLOW)
            {
                printf("OK\tvoted %d (%s, %+d)\n", id, reason, applied);
            }
            else
            {
                printf("ERR\t%s\n", reason);
            }
        }
        else if (strcmp(cmd, "REMOVE") == 0 && n >= 2)
        {
            int id = atoi(f[1]);
            if (pq_remove(pq, id, NULL))
            {
                rules_on_track_removed(re, id);
                printf("OK\tremoved %d\n", id);
            }
            else
            {
                printf("ERR\ttrack %d not in queue\n", id);
            }
        }
        else if (strcmp(cmd, "VIBE") == 0 && n >= 2)
        {
            int mode = atoi(f[1]);
            if (mode < VIBE_WARMUP || mode > VIBE_WINDDOWN)
            {
                printf("ERR\tinvalid vibe %d\n", mode);
            }
            else
            {
                pq_set_vibe_mode(pq, (VibeMode)mode, now);
                printf("OK\tvibe %d\n", mode);
            }
        }
        else if (strcmp(cmd, "POP") == 0)
        {
            Track t;
            pq_recalculate_scores(pq, now);
            if (pq_pop(pq, &t))
            {
                rules_on_track_played(re, &t, now);
                print_track("PLAYED", -1, &t);
            }
            else
            {
                printf("ERR\tqueue is empty\n");
            }
        }
        else if (strcmp(cmd, "DUMP") == 0)
        {
            Track t;
            int rank = 1;
            pq_recalculate_scores(pq, now);
            while (pq_pop(pq, &t))
                print_track("QUEUE", rank++, &t);
        }
        else
        {
            printf("ERR\tunknown or malformed command: %s\n", cmd);
        }
    }

    rules_destroy(re);
    pq_destroy(pq);
    return 0;
}
