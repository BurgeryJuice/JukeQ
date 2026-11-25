/*
 * smart_party_queue - command-line driver for the JukeQ priority queue.
 *
 * Reads tab-separated commands from stdin, runs them against a fresh
 * PriorityQueue, and prints tab-separated results to stdout. The process is
 * stateless between runs: the caller (e.g. the Streamlit UI) replays its
 * command log each time.
 *
 * Commands (one per line, fields separated by TAB):
 *   INIT   <capacity> <time_weight>
 *   AT     <unix_ts>                       set the clock used by later commands
 *   ADD    <id> <title> <artist> <added_by> <votes> <energy 0..1>
 *   VOTE   <id> <delta>
 *   REMOVE <id>
 *   VIBE   <0=warmup | 1=peak | 2=winddown>
 *   POP                                    play the top track
 *   DUMP                                   print the whole queue, best first
 *
 * Output lines:
 *   OK    <message>
 *   ERR   <message>
 *   PLAYED <id> <title> <artist> <added_by> <votes> <energy> <score> <reason>
 *   QUEUE <rank> <id> <title> <artist> <added_by> <votes> <energy> <score> <reason>
 */
#include "priorityqueue.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define LINE_MAX_LEN 1024
#define MAX_FIELDS 8

/* Split `line` in place on TABs (keeps empty fields). Returns field count. */
static int split_tabs(char *line, char *fields[], int max_fields) {
    int n = 0;
    char *p = line;
    while (n < max_fields) {
        fields[n++] = p;
        char *tab = strchr(p, '\t');
        if (!tab) break;
        *tab = '\0';
        p = tab + 1;
    }
    return n;
}

static void print_track(const char *tag, int rank, const Track *t) {
    if (rank >= 0) printf("%s\t%d\t", tag, rank);
    else           printf("%s\t", tag);
    printf("%d\t%s\t%s\t%s\t%d\t%.2f\t%.2f\t%s\n",
           t->track_id, t->title, t->artist, t->added_by,
           t->votes, t->energy, t->score, t->rank_reason);
}

int main(void) {
    PriorityQueue *pq = pq_create(16, 0.01);
    if (!pq) {
        printf("ERR\tout of memory\n");
        return 1;
    }

    time_t now = time(NULL);
    char line[LINE_MAX_LEN];

    while (fgets(line, sizeof line, stdin)) {
        line[strcspn(line, "\r\n")] = '\0';
        if (line[0] == '\0') continue;

        char *f[MAX_FIELDS];
        int n = split_tabs(line, f, MAX_FIELDS);
        const char *cmd = f[0];

        if (strcmp(cmd, "INIT") == 0 && n >= 3) {
            /* Rebuild the queue with the requested settings. */
            pq_destroy(pq);
            pq = pq_create(atoi(f[1]), atof(f[2]));
            if (!pq) { printf("ERR\tout of memory\n"); return 1; }

        } else if (strcmp(cmd, "AT") == 0 && n >= 2) {
            now = (time_t)atoll(f[1]);

        } else if (strcmp(cmd, "ADD") == 0 && n >= 7) {
            Track t;
            memset(&t, 0, sizeof t);
            t.track_id = atoi(f[1]);
            snprintf(t.title,    MAX_STR_LEN, "%s", f[2]);
            snprintf(t.artist,   MAX_STR_LEN, "%s", f[3]);
            snprintf(t.added_by, MAX_STR_LEN, "%s", f[4]);
            t.votes = atoi(f[5]);
            t.energy = atof(f[6]);
            if (t.energy < 0.0) t.energy = 0.0;
            if (t.energy > 1.0) t.energy = 1.0;
            t.added_time = now;
            if (pq_push(pq, t)) printf("OK\tadded %d\n", t.track_id);
            else                printf("ERR\tcould not add %d (duplicate id?)\n", t.track_id);

        } else if (strcmp(cmd, "VOTE") == 0 && n >= 3) {
            int id = atoi(f[1]);
            if (pq_update_votes(pq, id, atoi(f[2]), now)) printf("OK\tvoted %d\n", id);
            else printf("ERR\ttrack %d not in queue\n", id);

        } else if (strcmp(cmd, "REMOVE") == 0 && n >= 2) {
            int id = atoi(f[1]);
            if (pq_remove(pq, id, NULL)) printf("OK\tremoved %d\n", id);
            else printf("ERR\ttrack %d not in queue\n", id);

        } else if (strcmp(cmd, "VIBE") == 0 && n >= 2) {
            int mode = atoi(f[1]);
            if (mode < VIBE_WARMUP || mode > VIBE_WINDDOWN) {
                printf("ERR\tinvalid vibe %d\n", mode);
            } else {
                pq_set_vibe_mode(pq, (VibeMode)mode, now);
                printf("OK\tvibe %d\n", mode);
            }

        } else if (strcmp(cmd, "POP") == 0) {
            Track t;
            pq_recalculate_scores(pq, now);   /* scores age with wait time */
            if (pq_pop(pq, &t)) print_track("PLAYED", -1, &t);
            else printf("ERR\tqueue is empty\n");

        } else if (strcmp(cmd, "DUMP") == 0) {
            Track t;
            int rank = 1;
            pq_recalculate_scores(pq, now);
            while (pq_pop(pq, &t)) print_track("QUEUE", rank++, &t);

        } else {
            printf("ERR\tunknown or malformed command: %s\n", cmd);
        }
    }

    pq_destroy(pq);
    return 0;
}
