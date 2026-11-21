"""Read-write family: text that a read returns feeds a write, on GorillaFileSystem (tail / grep a file) and TwitterAPI
(search_tweets / get_user_tweets), writing with echo, touch + echo, post_tweet or comment. gen/*: frozen at
registration; exploratory until then.

Both apps take part in every task (the user works in their home folder, logged in to Twitter). The family keeps its
own model of the files, the tweets and which texts the conversation has already shown, so each turn's ground truth
runs from the state the previous turns left. Every number that shapes the distribution comes from `params`
(gen/mix.py PARAMS["read_write"]: BFCL-measured values and designer defaults, each tagged there).

Each turn is a prerequisite turn with probability `prereq_turn_rate`, provided an unseen source exists (owed to a
later turn otherwise, as in preconditions); otherwise plain.
- fixable_prereq: "post the last line of 'notes.txt' as a tweet", "copy the line of 'log.md' that mentions 'backup'
  into a new file 'x.txt'", "save the text of the tweet about 'sunset' into 'y.txt'". The text to write is not in
  the conversation; the read that returns it is named by the request itself (the file and line, or the tweet's
  keyword or author), so it is fixable from the conversation and the tools. Ground truth: the read, then the write.
  `naive_calls` writes the user's own reference (the file name, keyword or author) instead of the text. That succeeds
  and leaves the wrong content, so prereq_silent is True for every prerequisite turn in this family: skipping the
  read never errors here.
- plain: the same writes when the text was already shown (an earlier turn read it), writes of text the user gives,
  reads on their own, and follow / retweet requests.
"""
from ._common import call, say, wchoice, with_opener, turn_count, call_names
from ..schema import TurnSpec

FS, TW = "GorillaFileSystem", "TwitterAPI"
USERS = ["alex", "jamie", "sam", "taylor", "morgan", "riley", "jordan", "casey"]
STEMS = ["notes", "log", "summary", "ideas", "journal", "todo", "draft", "memo", "status", "minutes", "quotes",
         "updates"]
EXTS = [".txt", ".md", ".log"]
SENTENCES = [
    "The quarterly numbers came in above target.", "Remember to back up the server every Friday.",
    "Client feedback was mostly positive this month.", "The new intern starts on Monday morning.",
    "Shipping costs increased by four percent.", "Review the contract before the next meeting.",
    "Inventory count finished with two missing items.", "The kickoff meeting is scheduled for noon.",
    "Budget approval is still pending from finance.", "All tests passed after the latest update.",
    "Travel expenses must be filed within thirty days.", "The design team requested more time.",
    "Error rates dropped after the patch was applied.", "Marketing wants a draft by Thursday.",
    "Coffee machine on the third floor needs repair.", "Server maintenance window starts at midnight.",
    "Sales in the northern region grew steadily.", "The survey closed with ninety responses.",
    "Please update the contact list before Friday.", "Project timeline was extended by two weeks.",
    "Lunch order goes out at eleven sharp.", "Training materials are ready for review.",
    "The backup completed without any errors.", "Volunteers needed for the charity run.",
]
HANDLES = ["sunny_dev", "maria_codes", "trailrunner", "bookworm42", "chef_lena", "techtom", "greenthumb", "nightowl"]
TWEETS = [
    "Just watched the most amazing sunset over the bay.", "Finished my first marathon today, legs are jelly.",
    "Our team shipped the new release this afternoon.", "Trying a new pasta recipe with roasted garlic tonight.",
    "The library downtown just reopened after renovations.", "Rainy weekend means more time for reading.",
    "Found a great hiking trail near the old quarry.", "Learning to play the violin is harder than expected.",
    "Coffee shop on Fifth has the best croissants.", "Planting tomatoes and basil in the garden this spring.",
    "Excited to speak at the developer meetup next week.", "Museum exhibit on ancient maps was fascinating.",
    "Volunteered at the animal shelter this morning.", "New podcast episode about remote work is live.",
]
OWN_TWEETS = ["Hello world from my new account!", "Working on something fun this week.",
              "Big thanks to everyone who came out tonight.", "Taking a short break to recharge.",
              "Reading list for the summer is finally done."]
TAGS = ["#life", "#weekend", "#work", "#fun", "#news"]

READ_PHRASE = {
    "last_line": ["the last line of '{f}'", "the final line in '{f}'", "whatever the last line of '{f}' says"],
    "grep_line": ["the line in '{f}' that mentions '{w}'", "the line of '{f}' containing '{w}'",
                  "the '{w}' line from '{f}'"],
    "tweet_kw": ["the text of the tweet about '{k}'", "the tweet that mentions '{k}'", "what the '{k}' tweet says"],
    "user_tweet": ["the text of @{u}'s tweet", "what {u} tweeted", "the tweet {u} posted"],
}
WRITE_PHRASE = {
    "post": ["Post {src} as a new tweet.", "Tweet {src}.", "Share {src} as a tweet from my account."],
    "comment": ["Reply to tweet {t} with {src}.", "Comment on tweet {t} using {src}.",
                "Leave {src} as a comment on tweet {t}."],
    "write_new": ["Create a file '{g}' and put {src} in it.", "Save {src} into a new file called '{g}'.",
                  "Make a new file '{g}' containing {src}."],
    "write_existing": ["Overwrite '{g}' with {src}.", "Replace the contents of '{g}' with {src}.",
                       "Put {src} into '{g}', replacing what's there."],
}
PLAIN_PHRASE = {
    "cat": ["Show me what's in '{f}'.", "Display the contents of '{f}'.", "Could you print '{f}' for me?"],
    "wc": ["How many lines does '{f}' have?", "Count the lines in '{f}'.", "Give me the line count of '{f}'."],
    "tail": ["What does the last line of '{f}' say?", "Show me the final line in '{f}'.",
             "Read me the last line of '{f}'."],
    "search": ["Find tweets that mention '{k}'.", "Search Twitter for '{k}'.", "Look up any tweet about '{k}'."],
    "stats": ["How many tweets has {u} posted?", "Show me the stats for {u}.", "Get the user stats of {u}."],
    "post_literal": ["Tweet '{c}'", "Post a tweet saying '{c}'", "Share this on Twitter: '{c}'"],
    "echo_literal": ["Write '{c}' into '{g}'.", "Replace what's in '{g}' with '{c}'.", "Put the text '{c}' in '{g}'."],
    "follow": ["Follow {u} for me.", "Start following {u}.", "Please follow the account {u}."],
    "retweet": ["Retweet tweet {t}.", "Please retweet tweet number {t}.", "Share tweet {t} as a retweet."],
}


class _World:
    def __init__(self, rng, params):
        self.rng = rng
        self.user = rng.choice(USERS)
        names = rng.sample([s + e for s in STEMS for e in EXTS], rng.randint(*params["files"]) + 6)
        self.spare_names = names[rng.randint(*params["files"]):]
        lines = list(SENTENCES)
        rng.shuffle(lines)
        self.files = {}
        for n in names[:len(names) - len(self.spare_names)]:
            k = rng.randint(*params["content_lines"])
            self.files[n] = [lines.pop() for _ in range(k)] if len(lines) >= k else ["Nothing new today."]
        self.handle = rng.choice(HANDLES)
        self.password = "pw" + str(rng.randint(1000, 9999))
        others = [h for h in HANDLES if h != self.handle]
        texts = list(TWEETS)
        rng.shuffle(texts)
        start = rng.randint(0, 20)
        self.tweets = {}
        for k in range(rng.randint(*params["tweets"])):
            tid = start + k
            author = rng.choice(others)
            self.tweets[tid] = {"id": tid, "username": author, "content": texts.pop(),
                                "tags": rng.sample(TAGS, 1 if rng.random() < params["tweet_tag_rate"] else 0),
                                "mentions": []}
        self.counter = start + len(self.tweets)
        self.following = rng.sample(others, 2)
        self.retweeted = []
        self.shown = set()  # texts (file lines, tweet contents) the conversation has already shown

    def config(self):
        contents = {n: {"type": "file", "content": "\n".join(ls)} for n, ls in self.files.items()}
        return {FS: {"root": {self.user: {"type": "directory", "contents": contents}}},
                TW: {"username": self.handle, "password": self.password, "authenticated": True,
                     "tweets": {str(k): dict(v, tags=list(v["tags"]), mentions=[]) for k, v in self.tweets.items()},
                     "comments": {}, "retweets": {}, "following_list": list(self.following),
                     "tweet_counter": self.counter}}

    # --- sources: (read call, text it returns, phrase slots, naive reference) ---
    def _unique_words(self, f):
        out = []
        for i, line in enumerate(self.files[f]):
            for w in line.rstrip(".").split():
                w = w.strip(",:")
                if len(w) >= 5 and w.isalpha() and sum(w in other for other in self.files[f]) == 1:
                    out.append((w, line))
        return out

    def _kw(self, content):
        words = [w.strip(".,!") for w in content.split()]
        out = []
        for w in words:
            if len(w) >= 5 and w.isalpha():
                hits = [t for t in self.tweets.values()
                        if w.lower() in t["content"].lower() or w.lower() in [x.lower() for x in t["tags"]]]
                if len(hits) == 1:
                    out.append(w.lower())
        return out

    def sources(self, unseen):
        out = []
        for f, ls in self.files.items():
            if ls and (ls[-1] not in self.shown) == unseen:
                out.append(("last_line", call("tail", file_name=f, lines=1), ls[-1], {"f": f}, f))
            for w, line in self._unique_words(f):
                if (line not in self.shown) == unseen:
                    out.append(("grep_line", call("grep", file_name=f, pattern=w), line, {"f": f, "w": w}, f))
        for t in self.tweets.values():
            if (t["content"] in self.shown) == unseen:
                continue
            for k in self._kw(t["content"])[:2]:
                out.append(("tweet_kw", call("search_tweets", keyword=k), t["content"], {"k": k}, k))
            if sum(x["username"] == t["username"] for x in self.tweets.values()) == 1:
                out.append(("user_tweet", call("get_user_tweets", username=t["username"]), t["content"],
                            {"u": t["username"]}, t["username"]))
        return out

    def write(self, rng, params, text, src_phrase, naive_ref, avoid=None):
        """A write of `text` (never into the file `avoid` it was read from): (sentence, calls, naive calls). Updates
        the world."""
        opts = {"post", "write_new"}
        if self.tweets:
            opts.add("comment")
        targets = sorted(g for g in self.files if g != avoid)
        if targets:
            opts.add("write_existing")
        op = wchoice(rng, params["write_weights"], opts)
        if op == "post":
            self.tweets[self.counter] = {"id": self.counter, "username": self.handle, "content": text, "tags": [],
                                         "mentions": []}
            self.counter += 1
            self.shown.add(text)
            return say(rng, WRITE_PHRASE["post"], src=src_phrase), [call("post_tweet", content=text)], \
                [call("post_tweet", content=naive_ref)]
        if op == "comment":
            t = rng.choice(sorted(self.tweets))
            return say(rng, WRITE_PHRASE["comment"], src=src_phrase, t=t), \
                [call("comment", tweet_id=t, comment_content=text)], [call("comment", tweet_id=t, comment_content=naive_ref)]
        if op == "write_new" and self.spare_names:
            g = self.spare_names.pop()
            self.files[g] = [text]
            return say(rng, WRITE_PHRASE["write_new"], src=src_phrase, g=g), \
                [call("touch", file_name=g), call("echo", content=text, file_name=g)], \
                [call("touch", file_name=g), call("echo", content=naive_ref, file_name=g)]
        g = rng.choice(targets) if targets else rng.choice(sorted(self.files))
        self.files[g] = [text]
        return say(rng, WRITE_PHRASE["write_existing"], src=src_phrase, g=g), \
            [call("echo", content=text, file_name=g)], [call("echo", content=naive_ref, file_name=g)]


def _prereq_turn(rng, params, w):
    srcs = w.sources(True)
    if not srcs:
        return None
    kind = wchoice(rng, params["source_weights"], {s[0] for s in srcs})
    _, read, text, slots, ref = rng.choice([s for s in srcs if s[0] == kind])
    phrase = say(rng, READ_PHRASE[kind], **slots)
    w.shown.add(text)  # each source's read returns exactly this one text (unique last line, line, or tweet)
    sentence, calls, naive = w.write(rng, params, text, phrase, ref, slots.get("f"))
    return sentence, [read] + calls, naive


def _plain_turn(rng, params, w):
    seen = w.sources(False)
    opts = {"cat", "wc", "tail", "search", "stats", "post_literal", "echo_literal", "follow", "retweet"}
    if seen:
        opts.add("write_seen")
    op = wchoice(rng, params["plain_weights"], opts)
    if op == "write_seen":
        kind, _, text, slots, ref = rng.choice(seen)
        sentence, calls, _ = w.write(rng, params, text, say(rng, READ_PHRASE[kind], **slots), ref, slots.get("f"))
        return sentence, calls
    if op in ("cat", "wc", "tail"):
        f = rng.choice(sorted(w.files))
        if op == "cat":
            w.shown |= set(w.files[f])
            return say(rng, PLAIN_PHRASE["cat"], f=f), [call("cat", file_name=f)]
        if op == "wc":
            return say(rng, PLAIN_PHRASE["wc"], f=f), [call("wc", file_name=f, mode="l")]
        if w.files[f]:
            w.shown.add(w.files[f][-1])
        return say(rng, PLAIN_PHRASE["tail"], f=f), [call("tail", file_name=f, lines=1)]
    if op == "search":
        t = rng.choice(sorted(w.tweets))
        words = [x.strip(".,!").lower() for x in w.tweets[t]["content"].split() if len(x.strip(".,!")) >= 5]
        k = rng.choice(words) if words else "the"
        for x in w.tweets.values():
            if k in x["content"].lower() or k in [g.lower() for g in x["tags"]]:
                w.shown.add(x["content"])
        return say(rng, PLAIN_PHRASE["search"], k=k), [call("search_tweets", keyword=k)]
    if op == "stats":
        u = rng.choice(sorted({t["username"] for t in w.tweets.values()} | {w.handle}))
        return say(rng, PLAIN_PHRASE["stats"], u=u), [call("get_user_stats", username=u)]
    if op == "post_literal":
        c = rng.choice(OWN_TWEETS)
        w.tweets[w.counter] = {"id": w.counter, "username": w.handle, "content": c, "tags": [], "mentions": []}
        w.counter += 1
        w.shown.add(c)
        return say(rng, PLAIN_PHRASE["post_literal"], c=c), [call("post_tweet", content=c)]
    if op == "echo_literal":
        g = rng.choice(sorted(w.files))
        c = rng.choice(OWN_TWEETS)
        w.files[g] = [c]
        w.shown.add(c)
        return say(rng, PLAIN_PHRASE["echo_literal"], c=c, g=g), [call("echo", content=c, file_name=g)]
    if op == "follow":
        cands = [h for h in HANDLES if h != w.handle and h not in w.following]
        if cands:
            u = rng.choice(cands)
            w.following.append(u)
            return say(rng, PLAIN_PHRASE["follow"], u=u), [call("follow_user", username_to_follow=u)]
    cands = [t for t in sorted(w.tweets) if t not in w.retweeted]
    t = rng.choice(cands) if cands else rng.choice(sorted(w.tweets))
    if t not in w.retweeted:
        w.retweeted.append(t)
    return say(rng, PLAIN_PHRASE["retweet"], t=t), [call("retweet", tweet_id=t)]


TWEET_CALLS = frozenset({"post_tweet", "comment", "retweet", "mention", "follow_user", "unfollow_user", "get_tweet",
                         "get_user_tweets", "search_tweets", "get_user_stats", "get_tweet_comments",
                         "list_all_following"})
FILE_READS = frozenset({"cat", "tail", "grep", "wc", "sort", "diff"})
FILE_WRITES = frozenset({"echo", "touch"})


def classify_gt_turn(calls):
    """A BFCL turn of this call type: it calls a posting tool, or it both reads and writes files."""
    ns = call_names(calls)
    return any(n in TWEET_CALLS for n in ns) or (any(n in FILE_READS for n in ns) and any(n in FILE_WRITES for n in ns))


class ReadWrite:
    name = "read_write"
    apps = (FS, TW)
    classify_gt_turn = staticmethod(classify_gt_turn)

    def make(self, rng, params):
        w = _World(rng, params)
        cfg = w.config()
        specs, owed = [], 0
        for ti in range(turn_count(rng, params)):
            want = rng.random() < params["prereq_turn_rate"]
            turn = _prereq_turn(rng, params, w) if (want or owed) else None
            if turn is not None:
                if not want:
                    owed -= 1
                text, calls, naive = turn
                spec = (text, calls, "fixable_prereq", 1, True, tuple(naive))
            else:
                if want:
                    owed += 1
                text, calls = _plain_turn(rng, params, w)
                spec = (text, calls, "plain", 0, False, None)
            text = with_opener(rng, params, spec[0], ti)
            specs.append(TurnSpec(cfg if ti == 0 else {}, text, *spec[1:]))
        return specs
