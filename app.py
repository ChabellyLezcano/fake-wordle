from flask import Flask, render_template, request, redirect, url_for, session
from dataclasses import dataclass, field
import os
import random

app = Flask(__name__)
app.secret_key = "change_this_to_a_secret_key"  # change this for production

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
print("BASE_DIR:", BASE_DIR)

WORD_LENGTH = 5
MAX_ATTEMPTS = 6

# Paths to word lists (must match your real filenames)
ALLOWED_WORDS_PATH = os.path.join(BASE_DIR, "allowed-words.txt")
SOLUTION_WORDS_PATH = os.path.join(BASE_DIR, "solution-words.txt")

# Load ALL allowed guess words (global dictionary)
with open(ALLOWED_WORDS_PATH, encoding="utf-8") as f:
    ALLOWED_WORDS = {
        w.strip().upper()
        for w in f
        if w.strip() and len(w.strip()) == WORD_LENGTH
    }

# Load solution words (subset of allowed words, usually)
with open(SOLUTION_WORDS_PATH, encoding="utf-8") as f:
    SOLUTION_WORDS = [
        w.strip().upper()
        for w in f
        if w.strip() and len(w.strip()) == WORD_LENGTH
    ]

# Debug info on startup (optional)
print("=== DEBUG WORD LISTS ===")
print(f"Loaded {len(ALLOWED_WORDS)} allowed words")
print(f"Loaded {len(SOLUTION_WORDS)} solution words")
print("Sample allowed words:", list(ALLOWED_WORDS)[:10])
print("Sample solution words:", SOLUTION_WORDS[:10])
print("=========================")


@dataclass
class GameState:
    """
    Central game state manager for our Wordle clone.
    Stored in the session as a plain dict (see to_dict / from_dict).
    """
    solution: str
    attempts: list = field(default_factory=list)  # each attempt: {"word": str, "result": [..]}
    status: str = "playing"  # "playing" | "won" | "lost"
    max_attempts: int = MAX_ATTEMPTS
    total_games: int = 1
    total_wins: int = 0

    def make_guess(self, guess: str) -> None:
        """
        Apply a guess and update the game status accordingly.
        """
        if self.status != "playing":
            # Game is already finished, ignore extra guesses
            return

        guess = guess.upper()
        if len(guess) != WORD_LENGTH:
            raise ValueError("Invalid guess length")

        result = self._evaluate_guess(guess)
        self.attempts.append({"word": guess, "result": result})

        if guess == self.solution:
            self.status = "won"
            self.total_wins += 1
        elif len(self.attempts) >= self.max_attempts:
            self.status = "lost"

    def _evaluate_guess(self, guess: str) -> list:
        """
        Returns a list of statuses per letter:
        - "correct": correct letter in the correct position
        - "present": letter exists in the word but in another position
        - "absent" : letter is not in the word
        """
        solution_chars = list(self.solution)
        result = ["absent"] * WORD_LENGTH

        # First pass: mark correct letters
        for i, ch in enumerate(guess):
            if ch == solution_chars[i]:
                result[i] = "correct"
                solution_chars[i] = None  # mark as used

        # Second pass: mark present letters
        for i, ch in enumerate(guess):
            if result[i] == "correct":
                continue
            if ch in solution_chars:
                result[i] = "present"
                solution_chars[solution_chars.index(ch)] = None

        return result

    def to_dict(self) -> dict:
        """Serialize the GameState into a dict suitable for storing in the session."""
        return {
            "solution": self.solution,
            "attempts": self.attempts,
            "status": self.status,
            "max_attempts": self.max_attempts,
            "total_games": self.total_games,
            "total_wins": self.total_wins,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "GameState":
        """Recreate a GameState instance from a dict stored in the session."""
        return cls(
            solution=data["solution"],
            attempts=data.get("attempts", []),
            status=data.get("status", "playing"),
            max_attempts=data.get("max_attempts", MAX_ATTEMPTS),
            total_games=data.get("total_games", 1),
            total_wins=data.get("total_wins", 0),
        )


def start_new_game(keep_stats: bool = True) -> None:
    """
    Create a fresh game and store it in the session.

    If keep_stats is True, we preserve total_games and total_wins
    from the previous game state.
    """
    if keep_stats and "game" in session:
        prev = GameState.from_dict(session["game"])
        state = GameState(
            solution=random.choice(SOLUTION_WORDS),
            attempts=[],
            status="playing",
            max_attempts=MAX_ATTEMPTS,
            total_games=prev.total_games + 1,
            total_wins=prev.total_wins,
        )
    else:
        # First game or full reset: stats start from scratch
        state = GameState(
            solution=random.choice(SOLUTION_WORDS),
            attempts=[],
            status="playing",
            max_attempts=MAX_ATTEMPTS,
            total_games=1,
            total_wins=0,
        )

    session["game"] = state.to_dict()


def get_state() -> GameState:
    """
    Get the current GameState from the session.
    If none exists, create a new one.
    """
    if "game" not in session:
        start_new_game(keep_stats=False)
    return GameState.from_dict(session["game"])


def build_keyboard_map(attempts: list) -> dict:
    """
    Build a color map for the virtual keyboard based on previous attempts.

    Priority: correct > present > absent
    If the same letter appears with different statuses across attempts,
    we keep the "strongest" one.
    """
    priority = {"absent": 0, "present": 1, "correct": 2}
    keyboard = {}

    for attempt in attempts:
        word = attempt["word"]
        result = attempt["result"]
        for i, ch in enumerate(word):
            status = result[i]
            prev_status = keyboard.get(ch)
            if prev_status is None or priority[status] > priority[prev_status]:
                keyboard[ch] = status

    return keyboard


@app.route("/", methods=["GET", "POST"])
def game():
    state = get_state()
    error = None

    if request.method == "POST":
        action = request.form.get("action")

        if action == "guess":
            guess = request.form.get("guess", "").strip().upper()

            if len(guess) != WORD_LENGTH:
                error = f"Your guess must be {WORD_LENGTH} letters."
            elif guess not in ALLOWED_WORDS:
                error = "That word is not in the allowed dictionary."
            else:
                try:
                    state.make_guess(guess)
                    session["game"] = state.to_dict()
                except ValueError as e:
                    error = str(e)

        elif action == "new_word":
            # User wants to keep playing with a new word (preserve stats)
            start_new_game(keep_stats=True)
            return redirect(url_for("game"))

        elif action == "end_session":
            # User wants to reset everything
            session.clear()
            return redirect(url_for("game"))

    # Refresh state from session in case it changed
    state = get_state()
    keyboard_map = build_keyboard_map(state.attempts)

    # On-screen keyboard rows (including ENTER and DEL)
    keyboard_rows = [
        list("QWERTYUIOP"),
        list("ASDFGHJKL"),
        ["ENTER"] + list("ZXCVBNM") + ["DEL"],
    ]

    return render_template(
        "game.html",
        state=state,
        word_length=WORD_LENGTH,
        max_attempts=MAX_ATTEMPTS,
        error=error,
        keyboard_map=keyboard_map,
        keyboard_rows=keyboard_rows,
    )


if __name__ == "__main__":
    app.run(debug=True)
