import os
import os.path
import pathlib
import random

import dotenv
import praw
import praw.models
import praw.models.comment_forest
import praw.models.reddit
import praw.models.reddit.submission

from Network import ensure_network


class Reddit:
    dotenv.load_dotenv(pathlib.Path(__file__).with_name("RedditClient.env"))

    def __init__(
        self,
        ClientID: str | None = None,
        ClientSecret: str | None = None,
        ClientUsername: str | None = None,
    ) -> None:
        ensure_network(check_url="https://www.reddit.com/robots.txt")
        ClientID = ClientID or os.getenv("REDDIT_SCRIPT_CLIENTID")
        ClientSecret = ClientSecret or os.getenv("REDDIT_SCRIPT_SECRET")
        ClientUsername = ClientUsername or os.getenv("REDDIT_SCRIPT_USERNAME")
        Missing = [
            name
            for name, value in (
                ("REDDIT_SCRIPT_CLIENTID", ClientID),
                ("REDDIT_SCRIPT_SECRET", ClientSecret),
                ("REDDIT_SCRIPT_USERNAME", ClientUsername),
            )
            if not value
        ]
        if Missing:
            raise RuntimeError(
                "Missing Reddit configuration: "
                + ", ".join(Missing)
                + ". Copy RedditClient.env.example to RedditClient.env and fill in the values."
            )
        UserAgent = f"script: RedditStoryBot: 0.0.0 (by /u{ClientUsername})"
        self.reddit = praw.Reddit(
            client_id=ClientID, client_secret=ClientSecret, user_agent=UserAgent
        )
        self.RandomDefault = [
            "amiwrong",
            "offmychest",
            "AITAH",
            "AmItheAsshole",
            "TrueOffMyChest",
        ]  # TODO, add more subreddits to this list
        Undef = None
        # praw sadly doesnt have typehinting so im addding it here
        self.Submission: praw.models.reddit.submission.Submission = Undef
        self.SubmissionTitle: str = ""
        self.SubmissionScore: int = 0
        self.SubmissionCommentAmount: int = 0
        self.SubmissionAuthorName: str = ""
        self.SubmissionCommentsForest: praw.models.comment_forest.CommentForest = Undef
        self.SubmissionNSFW: bool = False
        self.SubmissionBody: str = ""
        self.SubmissionBodyOnly: bool = False
        self.SubmissionLink: str = ""
        self.SubmissionModPost: bool = False
        self.SubmissionShortLink: str = ""
        self.SubmissionLPermink: str = ""

    def getSubmissionURL(self, URL: str = "") -> praw.models.Submission:
        Submission: praw.models.Submission = self.reddit.submission(url=URL)
        print(f"Using {Submission.url}")
        # Copy PRAW attributes into the fields used by this application.
        self.Submission = Submission
        self.SubmissionTitle = Submission.title
        self.SubmissionScore = Submission.score
        self.SubmissionCommentAmount = Submission.num_comments
        self.SubmissionAuthorName = Submission.author.name
        self.SubmissionCommentsForest = Submission.comments
        self.SubmissionNSFW = Submission.over_18
        self.SubmissionBody = Submission.selftext
        self.SubmissionBodyOnly = Submission.is_self
        self.SubmissionLink = Submission.url
        self.SubmissionModPost = Submission.stickied
        self.SubmissionShortLink = Submission.shortlink
        self.SubmissionLPermink = Submission.permalink
        return Submission

    def getSubmissionSubreddit(
        self, subreddit: praw.models.Subreddit | str, Sortby: str, time_filter="all", limit=5
    ) -> praw.models.Submission:
        """
        Time_filter can be: "all", "day", "hour", "month", "week", or "year" (default: "all").
        """
        if isinstance(subreddit, str):
            subreddit = self.reddit.subreddit(subreddit.replace("r/", ""))
        match Sortby.lower():
            case "h" | "hot":
                Submission = random.choice(list(subreddit.hot(limit=limit)))
            case "c" | "controversial":
                Submission = random.choice(
                    list(subreddit.controversial(time_filter=time_filter, limit=limit))
                )
            case "n" | "new":
                Submission = random.choice(list(subreddit.new(limit=limit)))
            case "r" | "rising":
                Submission = random.choice(list(subreddit.rising(limit=limit)))
            case "t" | "top":
                Submission = random.choice(
                    list(subreddit.top(time_filter=time_filter, limit=limit))
                )
            case _:
                Submission = subreddit.random()
        # idk how to use super() so im doing it this way:
        self.Submission = Submission
        self.SubmissionTitle = Submission.title
        self.SubmissionScore = Submission.score
        self.SubmissionCommentAmount = Submission.num_comments
        self.SubmissionAuthorName = Submission.author.name
        self.SubmissionCommentsForest = Submission.comments
        self.SubmissionNSFW = Submission.over_18
        self.SubmissionBody = Submission.selftext
        self.SubmissionBodyOnly = Submission.is_self
        self.SubmissionLink = Submission.url
        self.SubmissionModPost = Submission.stickied
        self.SubmissionShortLink = Submission.shortlink
        self.SubmissionLPermink = Submission.permalink
        return Submission

    def getRandomSubreddit(
        self, List: list[str] | None = None, UseMulti: bool = False
    ) -> praw.models.Subreddit:
        if List is None:
            List = []
        if UseMulti and List:
            Subreddit = "+".join(List)
        elif not UseMulti and List:
            Subreddit = random.choice(List)
        elif UseMulti and not List:  # Empty lists are False
            Subreddit = "+".join(self.RandomDefault)
        elif not UseMulti and not List:
            Subreddit = random.choice(self.RandomDefault)
        return self.reddit.subreddit(Subreddit.replace("r/", ""))


# reddit.subreddit("test").random()


if __name__ == "__main__":
    A = Reddit()
    A.getSubmissionSubreddit("AmItheAsshole", "hot")
    print(A.Submission)
    print(A.SubmissionTitle)
    print(A.SubmissionScore)
    print(A.SubmissionCommentAmount)
    print(A.SubmissionAuthorName)
    print(A.SubmissionCommentsForest)
    print(A.SubmissionNSFW)
    print(A.SubmissionBody)
    print(A.SubmissionBodyOnly)
    print(A.SubmissionLink)
    print(A.SubmissionModPost)
    print(A.SubmissionShortLink)
    print(A.SubmissionLPermink)
