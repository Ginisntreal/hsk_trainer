PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    total_lessons INTEGER NOT NULL DEFAULT 15
);

CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    lesson_no INTEGER NOT NULL,
    title_zh TEXT NOT NULL,
    title_pinyin TEXT NOT NULL DEFAULT '',
    title_vi TEXT NOT NULL DEFAULT '',
    objectives TEXT NOT NULL DEFAULT '[]', -- JSON array of strings
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
    UNIQUE(book_id, lesson_no)
);

CREATE TABLE IF NOT EXISTS vocab (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id INTEGER NOT NULL,
    text_no INTEGER NOT NULL DEFAULT 1,
    hanzi TEXT NOT NULL,
    pinyin TEXT NOT NULL DEFAULT '',
    pos TEXT NOT NULL DEFAULT '',
    meaning_vi TEXT NOT NULL DEFAULT '',
    han_viet TEXT NOT NULL DEFAULT '',
    is_proper_noun INTEGER NOT NULL DEFAULT 0,
    audio_path TEXT DEFAULT NULL,
    FOREIGN KEY (lesson_id) REFERENCES lessons(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_vocab_lesson_id ON vocab(lesson_id);

CREATE TABLE IF NOT EXISTS dialogues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id INTEGER NOT NULL,
    text_no INTEGER NOT NULL,
    context_zh TEXT NOT NULL DEFAULT '',
    context_vi TEXT NOT NULL DEFAULT '',
    lines_json TEXT NOT NULL DEFAULT '[]', -- JSON array: [{speaker, gender, zh, pinyin, vi, audio_path}]
    FOREIGN KEY (lesson_id) REFERENCES lessons(id) ON DELETE CASCADE,
    UNIQUE(lesson_id, text_no)
);

CREATE INDEX IF NOT EXISTS idx_dialogues_lesson_id ON dialogues(lesson_id);

CREATE TABLE IF NOT EXISTS grammar_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id INTEGER NOT NULL,
    note_type TEXT NOT NULL CHECK (note_type IN ('grammar', 'tip')),
    title_zh TEXT NOT NULL DEFAULT '',
    title_vi TEXT NOT NULL DEFAULT '',
    explanation_vi TEXT NOT NULL DEFAULT '',
    examples_json TEXT NOT NULL DEFAULT '[]', -- JSON array: [{zh, pinyin, vi}]
    FOREIGN KEY (lesson_id) REFERENCES lessons(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_grammar_notes_lesson_id ON grammar_notes(lesson_id);

CREATE TABLE IF NOT EXISTS exercises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id INTEGER NOT NULL,
    ex_type TEXT NOT NULL CHECK (ex_type IN ('fill_blank', 'mcq')),
    question_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (lesson_id) REFERENCES lessons(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_exercises_lesson_id ON exercises(lesson_id);

CREATE TABLE IF NOT EXISTS srs_progress (
    vocab_id INTEGER PRIMARY KEY,
    ease_factor REAL NOT NULL DEFAULT 2.5,
    interval_days INTEGER NOT NULL DEFAULT 0,
    repetitions INTEGER NOT NULL DEFAULT 0,
    next_review_date TEXT DEFAULT NULL, -- ISO date YYYY-MM-DD
    last_reviewed_at TEXT DEFAULT NULL, -- ISO datetime
    FOREIGN KEY (vocab_id) REFERENCES vocab(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_srs_next_review ON srs_progress(next_review_date);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS handwriting_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vocab_id INTEGER DEFAULT NULL,
    target_hanzi TEXT NOT NULL DEFAULT '',
    recognized_hanzi TEXT NOT NULL DEFAULT '',
    is_correct INTEGER NOT NULL DEFAULT 0,
    beauty_score INTEGER NOT NULL DEFAULT 0,
    forgotten INTEGER NOT NULL DEFAULT 0,
    feedback_vi TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (vocab_id) REFERENCES vocab(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_handwriting_vocab_id ON handwriting_logs(vocab_id);
CREATE INDEX IF NOT EXISTS idx_handwriting_created_at ON handwriting_logs(created_at);
