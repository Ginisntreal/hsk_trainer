/**
 * HSK Trainer Frontend Logic
 * - Quản lý Sách, Bài học 1-15, Tab (Từ mới & Tập viết, Bài khóa, Ngữ pháp & Mẹo, Luyện tập)
 * - Flashcard 3D + phím tắt (Space, ArrowLeft, ArrowRight)
 * - Hanzi Writer (ô mễ, Animate thứ tự nét, Quiz tự viết, Ẩn/Hiện nét mờ)
 * - Audio local (/audio/...) + tự động fallback sang Web Speech API (zh-CN)
 * - SRS SM-2 (Ôn tập hôm nay & chấm Quên/Khó/Thuộc)
 */

const state = {
  books: [],
  currentBookId: null,
  currentBookMeta: null,
  lessons: [],
  currentLessonId: null,
  lessonDetail: null,
  activeTab: "vocab",
  viewMode: "lesson", // "lesson" | "srs"

  // Vocab / Flashcard
  vocabFilter: "all",
  filteredVocab: [],
  vocabIndex: 0,
  isFlipped: false,

  // Hanzi Writer
  writers: [],
  showOutline: true,
  hanziAnimToken: 0,

  // Dialogues
  showPinyin: true,
  showVi: true,
  speechRate: 1.0,
  playingDialogueId: null,
  playbackToken: 0,
  currentAudioEl: null,

  // Exercises
  exerciseAnswers: {},
  exerciseSubmitted: false,

  // SRS Due Deck
  srsDueItems: [],
  srsIndex: 0,
  srsFlipped: false,

  // Paper Writing (Camera AI)
  paperMode: "guided", // "guided" | "memory" | "free"
  paperVocabIndex: 0,
  paperPeeked: false,
  paperStream: null,
  paperMirror: false,
  paperRotate: 0, // 0, 90, 180, 270
  paperEvaluating: false,
  aiSettings: null,
};

// ---------------------------------------------------------------------------
// Utilities & API
// ---------------------------------------------------------------------------

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

let toastTimer = null;
function showToast(message) {
  const el = $("global-toast");
  el.textContent = message;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 2600);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`HTTP ${res.status}: ${errText}`);
  }
  return res.json();
}

// ---------------------------------------------------------------------------
// Audio Player (Local MP3 + Web Speech API zh-CN fallback)
// ---------------------------------------------------------------------------

function stopAllAudio() {
  state.playbackToken += 1;
  state.playingDialogueId = null;
  if (state.currentAudioEl) {
    try {
      state.currentAudioEl.pause();
      state.currentAudioEl.currentTime = 0;
    } catch (_) {}
    state.currentAudioEl = null;
  }
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  document.querySelectorAll(".dialogue-line-active").forEach((el) => {
    el.classList.remove("dialogue-line-active", "ring-2", "ring-rose-400");
  });
  updateDialoguePlayButtons();
}

function speakWithWebSpeech(text, { rate = 1.0, gender = "female" } = {}) {
  return new Promise((resolve) => {
    if (!("speechSynthesis" in window) || !text) {
      resolve();
      return;
    }
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = "zh-CN";
    utter.rate = rate;

    const voices = window.speechSynthesis.getVoices();
    const zhVoices = voices.filter((v) => v.lang && v.lang.toLowerCase().startsWith("zh"));
    if (zhVoices.length > 0) {
      const preferMale = gender === "male";
      const match = zhVoices.find((v) =>
        preferMale
          ? /yunxi|kangkang|male|man/i.test(v.name)
          : /xiaoxiao|yaoyao|huihui|female|woman/i.test(v.name)
      );
      utter.voice = match || zhVoices[0];
    }

    utter.onend = () => resolve();
    utter.onerror = () => resolve();
    window.speechSynthesis.speak(utter);
  });
}

function playAudioOrTTS({ audioPath, text, rate = 1.0, gender = "female" }) {
  return new Promise((resolve) => {
    if (state.currentAudioEl) {
      try {
        state.currentAudioEl.pause();
      } catch (_) {}
      state.currentAudioEl = null;
    }

    if (audioPath) {
      const audio = new Audio(audioPath);
      audio.playbackRate = rate;
      state.currentAudioEl = audio;
      let finished = false;
      const done = () => {
        if (!finished) {
          finished = true;
          if (state.currentAudioEl === audio) state.currentAudioEl = null;
          resolve();
        }
      };
      audio.onended = done;
      audio.onerror = async () => {
        if (state.currentAudioEl === audio) state.currentAudioEl = null;
        await speakWithWebSpeech(text, { rate, gender });
        done();
      };
      audio.play().catch(async () => {
        if (state.currentAudioEl === audio) state.currentAudioEl = null;
        await speakWithWebSpeech(text, { rate, gender });
        done();
      });
    } else {
      speakWithWebSpeech(text, { rate, gender }).then(resolve);
    }
  });
}

// ---------------------------------------------------------------------------
// Data Loading & Sidebar Rendering
// ---------------------------------------------------------------------------

async function loadBooksAndInit() {
  try {
    state.books = await apiFetch("/api/books");
    const select = $("book-select");
    select.innerHTML = "";

    if (state.books.length === 0) {
      select.innerHTML = `<option value="">Chưa có dữ liệu sách</option>`;
      $("lesson-list").innerHTML = `
        <div class="p-3 text-xs text-slate-500 bg-slate-50 rounded-xl border border-slate-200">
          Chưa có dữ liệu. Hãy chạy <code>python pipeline/seed_sample.py</code> để nạp Bài 1 mẫu.
        </div>`;
      return;
    }

    for (const book of state.books) {
      const opt = document.createElement("option");
      opt.value = book.id;
      opt.textContent = book.title;
      select.appendChild(opt);
    }

    state.currentBookId = state.books[0].id;
    select.value = String(state.currentBookId);

    await Promise.all([loadBookLessons(state.currentBookId), refreshSrsDueBadge()]);

    if (state.lessons.length > 0) {
      await loadLesson(state.lessons[0].id);
    }
  } catch (err) {
    console.error(err);
    showToast("Lỗi kết nối máy chủ API.");
  }
}

async function refreshSrsDueBadge() {
  try {
    const data = await apiFetch("/api/srs/due");
    state.srsDueItems = data.items || [];
    const badge = $("srs-due-badge");
    badge.textContent = String(data.due_count || 0);
    badge.className =
      data.due_count > 0
        ? "inline-flex items-center justify-center min-w-[24px] h-6 px-2 rounded-full text-xs font-bold bg-rose-600 text-white"
        : "inline-flex items-center justify-center min-w-[24px] h-6 px-2 rounded-full text-xs font-bold bg-amber-400/80 text-amber-950";
  } catch (err) {
    console.error("Failed to fetch due count", err);
  }
}

async function loadBookLessons(bookId) {
  const data = await apiFetch(`/api/books/${bookId}/lessons`);
  state.currentBookMeta = data.book;
  state.lessons = data.lessons || [];
  renderSidebarLessons();
}

function renderSidebarLessons() {
  const container = $("lesson-list");
  const totalSlots = Math.max(
    state.currentBookMeta?.total_lessons || 15,
    ...state.lessons.map((l) => l.lesson_no)
  );
  const byNo = new Map(state.lessons.map((l) => [l.lesson_no, l]));

  $("sidebar-lesson-summary").textContent = `${state.lessons.length}/${totalSlots} bài đã nạp`;

  let html = "";
  for (let no = 1; no <= totalSlots; no++) {
    const lesson = byNo.get(no);
    if (lesson) {
      const isActive = state.viewMode === "lesson" && state.currentLessonId === lesson.id;
      const activeCls = isActive
        ? "bg-rose-50 border-rose-200 text-rose-900 shadow-xs"
        : "bg-white hover:bg-slate-50 border-transparent text-slate-700";

      html += `
        <button type="button" data-lesson-id="${lesson.id}"
          class="lesson-nav-btn w-full text-left px-3 py-2.5 rounded-xl border transition ${activeCls}">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-bold ${isActive ? "text-rose-600" : "text-slate-400"}">Bài ${no}</span>
            <div class="flex items-center gap-1.5">
              ${
                lesson.due_count > 0
                  ? `<span class="px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800">${lesson.due_count} ôn</span>`
                  : ""
              }
              <span class="text-[10px] font-semibold text-slate-400">${lesson.progress_pct}%</span>
            </div>
          </div>
          <div class="font-zh text-sm font-semibold truncate mt-0.5">${escapeHtml(lesson.title_zh)}</div>
          <div class="text-xs text-slate-500 truncate">${escapeHtml(lesson.title_vi)}</div>
          <div class="mt-1.5 h-1 w-full bg-slate-100 rounded-full overflow-hidden">
            <div class="h-full bg-rose-500 rounded-full transition-all" style="width: ${lesson.progress_pct}%"></div>
          </div>
        </button>
      `;
    } else {
      html += `
        <div class="w-full text-left px-3 py-2 rounded-xl border border-transparent text-slate-400 opacity-65 select-none flex items-center justify-between">
          <div>
            <span class="text-xs font-semibold">Bài ${no}</span>
            <span class="text-[11px] ml-2">Chưa nạp dữ liệu</span>
          </div>
          <span class="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-400">PDF</span>
        </div>
      `;
    }
  }
  container.innerHTML = html;

  container.querySelectorAll(".lesson-nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = Number(btn.dataset.lessonId);
      switchToLessonView();
      loadLesson(id);
    });
  });
}

async function loadLesson(lessonId) {
  stopAllAudio();
  state.currentLessonId = lessonId;
  const detail = await apiFetch(`/api/lessons/${lessonId}`);
  state.lessonDetail = detail;
  state.vocabFilter = "all";
  state.vocabIndex = 0;
  state.isFlipped = false;
  state.exerciseAnswers = {};
  state.exerciseSubmitted = false;

  renderSidebarLessons();
  renderLessonHeader();
  applyVocabFilter("all");
  renderDialogues();
  renderGrammarNotes();
  renderExercises();
  state.paperVocabIndex = 0;
  state.paperPeeked = false;
  renderPaperTargetCard();
  updateTabCounts();
}

function renderLessonHeader() {
  const info = state.lessonDetail.info;
  $("lesson-badge").textContent = `Bài ${info.lesson_no}`;
  $("lesson-book-label").textContent = info.book_title || "";
  $("lesson-title-zh").textContent = info.title_zh;
  $("lesson-title-pinyin").textContent = info.title_pinyin;
  $("lesson-title-vi").textContent = info.title_vi;

  const list = $("lesson-objectives-list");
  if (info.objectives && info.objectives.length > 0) {
    list.innerHTML = info.objectives
      .map(
        (obj) => `
        <li class="flex items-start gap-2">
          <span class="mt-1.5 w-1.5 h-1.5 rounded-full bg-rose-500 shrink-0"></span>
          <span>${escapeHtml(obj)}</span>
        </li>`
      )
      .join("");
    $("lesson-objectives-box").classList.remove("hidden");
  } else {
    $("lesson-objectives-box").classList.add("hidden");
  }
}

function updateTabCounts() {
  const d = state.lessonDetail;
  $("tab-count-vocab").textContent = String(d.vocab.length);
  $("tab-count-dialogues").textContent = String(d.dialogues.length);
  $("tab-count-grammar").textContent = String(d.grammar_notes.length);
  $("tab-count-exercises").textContent = String(d.exercises.length);
}

// ---------------------------------------------------------------------------
// Tab 1: Từ mới, Flashcard & Hanzi Writer
// ---------------------------------------------------------------------------

function applyVocabFilter(filterVal) {
  state.vocabFilter = filterVal;
  const allVocab = state.lessonDetail?.vocab || [];
  state.filteredVocab =
    filterVal === "all"
      ? [...allVocab]
      : allVocab.filter((v) => String(v.text_no) === String(filterVal));
  state.vocabIndex = 0;
  state.isFlipped = false;

  document.querySelectorAll(".vocab-filter-btn").forEach((btn) => {
    const active = btn.dataset.textFilter === String(filterVal);
    btn.className = active
      ? "vocab-filter-btn px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 text-white"
      : "vocab-filter-btn px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-100 text-slate-600 hover:bg-slate-200";
  });

  renderCurrentFlashcard();
  renderVocabGrid();
}

function formatSrsMeta(srs) {
  if (!srs || !srs.last_reviewed_at) return "Mới • Chưa ôn tập";
  if (srs.is_due) return `Đến hạn ôn hôm nay (EF ${srs.ease_factor})`;
  return `Ôn tiếp: ${srs.next_review_date} • Lần lặp: ${srs.repetitions}`;
}

function srsBadgeHtml(srs) {
  const st = srs?.status || "new";
  if (st === "due") {
    return `<span class="text-[10px] px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 font-semibold">Cần ôn</span>`;
  }
  if (st === "mastered") {
    return `<span class="text-[10px] px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-700 font-semibold">Đã thuộc</span>`;
  }
  if (st === "learning") {
    return `<span class="text-[10px] px-1.5 py-0.5 rounded bg-sky-100 text-sky-700 font-semibold">Đang học</span>`;
  }
  return `<span class="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-500 font-medium">Mới</span>`;
}

function renderCurrentFlashcard() {
  const list = state.filteredVocab;
  const inner = $("flashcard-inner");
  inner.classList.toggle("is-flipped", state.isFlipped);

  if (list.length === 0) {
    $("fc-counter").textContent = "0 / 0";
    $("fc-hanzi").textContent = "—";
    $("fc-back-hanzi").textContent = "—";
    $("fc-pinyin").textContent = "";
    $("fc-meaning").textContent = "Không có từ mới trong mục này.";
    $("hanzi-writer-container").innerHTML = `<p class="text-xs text-slate-400">Không có chữ Hán để tập viết.</p>`;
    return;
  }

  const item = list[state.vocabIndex];
  $("fc-counter").textContent = `${state.vocabIndex + 1} / ${list.length}`;
  $("fc-srs-meta").textContent = formatSrsMeta(item.srs);
  $("fc-text-badge").textContent = `Bài khóa ${item.text_no}`;
  $("fc-proper-badge").classList.toggle("hidden", !item.is_proper_noun);

  $("fc-hanzi").textContent = item.hanzi;
  $("fc-back-hanzi").textContent = item.hanzi;
  $("fc-pinyin").textContent = item.pinyin;
  $("fc-pos").textContent = item.pos || "Từ mới";
  $("fc-hanviet").textContent = item.han_viet ? `Hán Việt: ${item.han_viet}` : "Hán Việt: —";
  $("fc-meaning").textContent = item.meaning_vi;

  renderHanziWriters(item.hanzi);
  highlightActiveVocabCard();
}

function renderVocabGrid() {
  const grid = $("vocab-grid");
  const list = state.filteredVocab;
  if (list.length === 0) {
    grid.innerHTML = `<p class="text-sm text-slate-400 col-span-full">Chưa có từ mới.</p>`;
    return;
  }

  grid.innerHTML = list
    .map(
      (v, idx) => `
      <button type="button" data-vocab-idx="${idx}"
        class="vocab-card-btn text-left p-3 rounded-xl border transition flex items-start justify-between gap-2 bg-white hover:border-rose-300 border-slate-200">
        <div class="min-w-0">
          <div class="flex items-center gap-2">
            <span class="font-zh text-xl font-bold text-slate-900">${escapeHtml(v.hanzi)}</span>
            <span class="text-xs font-medium text-rose-600">${escapeHtml(v.pinyin)}</span>
          </div>
          <p class="text-xs text-slate-600 truncate mt-0.5">${escapeHtml(v.meaning_vi)}</p>
          <p class="text-[11px] text-slate-400 mt-0.5">${escapeHtml(v.han_viet || "")} ${v.pos ? "• " + escapeHtml(v.pos) : ""}</p>
        </div>
        <div class="flex flex-col items-end gap-1 shrink-0">
          ${srsBadgeHtml(v.srs)}
          ${v.is_proper_noun ? `<span class="text-[10px] px-1.5 py-0.5 rounded bg-purple-100 text-purple-700 font-medium">专名</span>` : ""}
        </div>
      </button>
    `
    )
    .join("");

  grid.querySelectorAll(".vocab-card-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.vocabIndex = Number(btn.dataset.vocabIdx);
      state.isFlipped = false;
      renderCurrentFlashcard();
    });
  });

  highlightActiveVocabCard();
}

function highlightActiveVocabCard() {
  document.querySelectorAll(".vocab-card-btn").forEach((btn) => {
    const isCurrent = Number(btn.dataset.vocabIdx) === state.vocabIndex;
    btn.classList.toggle("border-rose-500", isCurrent);
    btn.classList.toggle("bg-rose-50/50", isCurrent);
    btn.classList.toggle("ring-1", isCurrent);
    btn.classList.toggle("ring-rose-300", isCurrent);
    btn.classList.toggle("border-slate-200", !isCurrent);
    btn.classList.toggle("bg-white", !isCurrent);
  });
}

// Hanzi Writer Integration
function extractHanziChars(text) {
  return Array.from(text || "").filter((ch) => /[\u4e00-\u9fff]/.test(ch));
}

function renderHanziWriters(word) {
  state.hanziAnimToken += 1;
  const container = $("hanzi-writer-container");
  container.innerHTML = "";
  state.writers = [];

  const chars = extractHanziChars(word);
  if (chars.length === 0) {
    container.innerHTML = `<p class="text-xs text-slate-400">Từ này không chứa ký tự chữ Hán.</p>`;
    return;
  }

  if (typeof window.HanziWriter === "undefined") {
    container.innerHTML = `<p class="text-xs text-amber-700 bg-amber-50 px-3 py-2 rounded-lg border border-amber-200">
      Không thể tải thư viện Hanzi Writer (cần kết nối mạng cho CDN).</p>`;
    return;
  }

  $("writer-status").textContent = `Đang chọn từ "${word}" (${chars.length} chữ Hán) — nhấn nút phía trên để xem nét hoặc tự viết.`;

  chars.forEach((ch, idx) => {
    const wrapper = document.createElement("div");
    wrapper.className = "flex flex-col items-center gap-1.5";

    const box = document.createElement("div");
    box.id = `hw-box-${idx}`;
    box.className = "mizige-box";
    wrapper.appendChild(box);

    const caption = document.createElement("div");
    caption.className = "flex items-center gap-2 text-xs text-slate-500";
    caption.innerHTML = `<span class="font-zh font-bold text-slate-700">${escapeHtml(ch)}</span>
      <button type="button" class="hw-single-anim text-rose-600 hover:underline">Xem nét</button>`;
    wrapper.appendChild(caption);

    container.appendChild(wrapper);

    const writer = window.HanziWriter.create(box, ch, {
      width: 146,
      height: 146,
      padding: 10,
      showOutline: state.showOutline,
      strokeAnimationSpeed: 1.1,
      delayBetweenStrokes: 220,
      strokeColor: "#1e293b",
      outlineColor: "#cbd5e1",
      drawingColor: "#e11d48",
      highlightColor: "#f59e0b",
      radicalColor: "#be123c",
    });

    caption.querySelector(".hw-single-anim").addEventListener("click", () => {
      box.classList.remove("quiz-active", "quiz-done");
      const currentVocab = state.filteredVocab[state.vocabIndex];
      const useWordAudio = currentVocab && chars.length === 1 ? currentVocab.audio_path : null;
      stopAllAudio();
      playAudioOrTTS({ audioPath: useWordAudio, text: ch, rate: 0.95 });
      writer.animateCharacter();
    });

    state.writers.push({ writer, box, ch });
  });
}

async function animateAllHanzi() {
  if (state.writers.length === 0) return;
  const token = ++state.hanziAnimToken;
  const currentVocab = state.filteredVocab[state.vocabIndex];
  const isMultiChar = state.writers.length >= 2;

  $("writer-status").textContent = isMultiChar
    ? "Đang trình chiếu nét và đọc chậm từng chữ..."
    : "Đang trình chiếu thứ tự nét chuẩn...";

  stopAllAudio();

  if (!isMultiChar) {
    const item = state.writers[0];
    item.box.classList.remove("quiz-active", "quiz-done");
    const audioP = playAudioOrTTS({
      audioPath: currentVocab?.audio_path || null,
      text: currentVocab?.hanzi || item.ch,
      rate: 0.85,
    });
    const animP = new Promise((resolve) => {
      item.writer.animateCharacter({ onComplete: resolve });
    });
    await Promise.all([audioP, animP]);
  } else {
    for (let i = 0; i < state.writers.length; i++) {
      if (state.hanziAnimToken !== token) return;
      const item = state.writers[i];
      item.box.classList.remove("quiz-active", "quiz-done");
      item.box.classList.add("ring-2", "ring-rose-400");
      $("writer-status").textContent = `Đang viết & đọc chữ "${item.ch}" (${i + 1}/${state.writers.length})...`;

      // Đọc chậm từng chữ đồng bộ với thời gian viết nét chữ đó
      const speakCharP = playAudioOrTTS({
        audioPath: null,
        text: item.ch,
        rate: 0.7,
      });
      const animCharP = new Promise((resolve) => {
        item.writer.animateCharacter({ onComplete: resolve });
      });

      await Promise.all([speakCharP, animCharP]);
      item.box.classList.remove("ring-2", "ring-rose-400");
      if (state.hanziAnimToken !== token) return;
      await new Promise((r) => setTimeout(r, 150));
    }

    // Sau khi viết xong từng chữ, đọc ghép lại cả từ 1 lần cho tự nhiên
    if (state.hanziAnimToken === token && currentVocab) {
      $("writer-status").textContent = `Đọc lại cả từ: "${currentVocab.hanzi}"`;
      await playAudioOrTTS({
        audioPath: currentVocab.audio_path,
        text: currentVocab.hanzi,
        rate: 0.9,
      });
    }
  }

  if (state.hanziAnimToken === token) {
    $("writer-status").textContent = "Hoàn thành trình chiếu thứ tự nét!";
  }
}

function startHanziQuiz() {
  if (state.writers.length === 0) return;
  let completed = 0;
  const total = state.writers.length;
  $("writer-status").textContent = `Chế độ tự viết thử: Dùng chuột vẽ từng nét vào ô mễ (0/${total} chữ xong).`;

  state.writers.forEach(({ writer, box, ch }) => {
    box.classList.remove("quiz-done");
    box.classList.add("quiz-active");
    writer.quiz({
      showHintAfterMisses: 2,
      highlightOnComplete: true,
      onMistake: () => {
        $("writer-status").textContent = `Chữ "${ch}": Nét chưa đúng hướng hoặc sai thứ tự — thử lại nhé!`;
      },
      onComplete: (summary) => {
        completed += 1;
        box.classList.remove("quiz-active");
        box.classList.add("quiz-done");
        if (completed >= total) {
          $("writer-status").textContent = `Xuất sắc! Bạn đã viết xong toàn bộ ${total} chữ (số lần nhầm ở chữ cuối: ${summary.totalMistakes}).`;
          showToast("Hoàn thành tập viết chữ Hán!");
        } else {
          $("writer-status").textContent = `Tốt lắm! Đã hoàn thành chữ "${ch}" (${completed}/${total}).`;
        }
      },
    });
  });
}

async function submitVocabSrsRating(quality) {
  const item = state.filteredVocab[state.vocabIndex];
  if (!item) return;

  try {
    const res = await apiFetch("/api/srs/review", {
      method: "POST",
      body: JSON.stringify({ vocab_id: item.id, quality }),
    });
    item.srs = res.srs;

    const labelMap = { 0: "Quên (ôn lại hôm nay)", 3: "Khó", 5: "Thuộc" };
    showToast(`${item.hanzi}: ${labelMap[quality]} → Lịch ôn: ${res.srs.next_review_date}`);

    // Cập nhật UI & chuyển sang từ tiếp theo nếu còn
    renderVocabGrid();
    if (state.vocabIndex < state.filteredVocab.length - 1) {
      state.vocabIndex += 1;
      state.isFlipped = false;
    }
    renderCurrentFlashcard();

    await Promise.all([refreshSrsDueBadge(), loadBookLessons(state.currentBookId)]);
  } catch (err) {
    console.error(err);
    showToast("Không thể lưu tiến độ SRS.");
  }
}

// ---------------------------------------------------------------------------
// Tab 2: Bài khóa (课文 1-3)
// ---------------------------------------------------------------------------

function renderDialogues() {
  const container = $("dialogues-container");
  const dialogues = state.lessonDetail?.dialogues || [];

  if (dialogues.length === 0) {
    container.innerHTML = `<p class="text-sm text-slate-400">Chưa có bài khóa hội thoại.</p>`;
    return;
  }

  container.innerHTML = dialogues
    .map((dlg) => {
      // Phân vai trái/phải theo thứ tự xuất hiện người nói
      const speakerOrder = [];
      const bubblesHtml = dlg.lines
        .map((line, idx) => {
          if (!speakerOrder.includes(line.speaker)) speakerOrder.push(line.speaker);
          const isRight = speakerOrder.indexOf(line.speaker) % 2 === 1;
          const isMale = line.gender === "male";
          const avatarBg = isMale ? "bg-sky-100 text-sky-700" : "bg-rose-100 text-rose-700";
          const bubbleBg = isRight
            ? "bg-rose-50/80 border-rose-200/80"
            : "bg-slate-50 border-slate-200/80";

          return `
            <div id="dlg-line-${dlg.id}-${idx}" class="flex items-start gap-3 ${isRight ? "flex-row-reverse" : ""}">
              <div class="w-9 h-9 rounded-full ${avatarBg} flex items-center justify-center text-xs font-bold shrink-0 mt-1" title="${escapeHtml(line.speaker)}">
                ${isMale ? "男" : "女"}
              </div>
              <div class="max-w-[82%] sm:max-w-[75%] rounded-2xl border ${bubbleBg} px-4 py-3 shadow-2xs transition">
                <div class="flex items-center justify-between gap-4 mb-1">
                  <span class="text-xs font-semibold text-slate-500">${escapeHtml(line.speaker)}</span>
                  <button type="button" data-dlg-id="${dlg.id}" data-line-idx="${idx}"
                    class="btn-play-line text-rose-600 hover:text-rose-700 p-1 rounded-full hover:bg-rose-100/70 transition" title="Nghe câu này">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                      <path stroke-linecap="round" stroke-linejoin="round" d="M15.536 8.464a5 5 0 010 7.072M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z" />
                    </svg>
                  </button>
                </div>
                <p class="font-zh text-lg sm:text-xl font-medium text-slate-900 leading-snug">${escapeHtml(line.zh)}</p>
                <p class="dialogue-pinyin text-sm text-rose-600 font-medium mt-1 ${state.showPinyin ? "" : "hidden"}">${escapeHtml(line.pinyin)}</p>
                <p class="dialogue-vi text-sm text-slate-600 mt-1 ${state.showVi ? "" : "hidden"}">${escapeHtml(line.vi)}</p>
              </div>
            </div>
          `;
        })
        .join("");

      return `
        <article class="rounded-2xl border border-slate-200 bg-white overflow-hidden shadow-2xs">
          <div class="px-5 py-3.5 bg-slate-50/90 border-b border-slate-200/80 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 class="text-sm font-bold text-slate-800">课文 ${dlg.text_no} — Bài khóa ${dlg.text_no}</h3>
              ${
                dlg.context_vi || dlg.context_zh
                  ? `<p class="text-xs text-slate-500 mt-0.5">${escapeHtml(dlg.context_vi || dlg.context_zh)}</p>`
                  : ""
              }
            </div>
            <button type="button" data-play-dlg="${dlg.id}"
              class="btn-play-dialogue px-3.5 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold shadow-sm transition flex items-center gap-1.5">
              <span>▶ Phát cả đoạn</span>
            </button>
          </div>
          <div class="p-5 space-y-4">
            ${bubblesHtml}
          </div>
        </article>
      `;
    })
    .join("");

  container.querySelectorAll(".btn-play-line").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const dlgId = Number(btn.dataset.dlgId);
      const lineIdx = Number(btn.dataset.lineIdx);
      const dlg = state.lessonDetail.dialogues.find((d) => d.id === dlgId);
      if (!dlg || !dlg.lines[lineIdx]) return;
      stopAllAudio();
      const token = state.playbackToken;
      const line = dlg.lines[lineIdx];
      const bubble = $(`dlg-line-${dlgId}-${lineIdx}`)?.querySelector("div.rounded-2xl");
      bubble?.classList.add("dialogue-line-active", "ring-2", "ring-rose-400");
      await playAudioOrTTS({
        audioPath: line.audio_path,
        text: line.zh,
        rate: state.speechRate,
        gender: line.gender,
      });
      if (state.playbackToken === token) {
        bubble?.classList.remove("dialogue-line-active", "ring-2", "ring-rose-400");
      }
    });
  });

  container.querySelectorAll(".btn-play-dialogue").forEach((btn) => {
    btn.addEventListener("click", () => {
      const dlgId = Number(btn.dataset.playDlg);
      if (state.playingDialogueId === dlgId) {
        stopAllAudio();
      } else {
        playWholeDialogue(dlgId);
      }
    });
  });
}

function updateDialoguePlayButtons() {
  document.querySelectorAll(".btn-play-dialogue").forEach((btn) => {
    const dlgId = Number(btn.dataset.playDlg);
    const isPlaying = state.playingDialogueId === dlgId;
    btn.innerHTML = isPlaying ? "<span>⏹ Dừng phát</span>" : "<span>▶ Phát cả đoạn</span>";
    btn.classList.toggle("bg-slate-800", isPlaying);
    btn.classList.toggle("hover:bg-slate-900", isPlaying);
    btn.classList.toggle("bg-rose-600", !isPlaying);
    btn.classList.toggle("hover:bg-rose-700", !isPlaying);
  });
}

async function playWholeDialogue(dlgId) {
  const dlg = state.lessonDetail?.dialogues?.find((d) => d.id === dlgId);
  if (!dlg) return;

  stopAllAudio();
  const token = state.playbackToken;
  state.playingDialogueId = dlgId;
  updateDialoguePlayButtons();

  for (let i = 0; i < dlg.lines.length; i++) {
    if (state.playbackToken !== token) return;
    const line = dlg.lines[i];
    const bubble = $(`dlg-line-${dlgId}-${i}`)?.querySelector("div.rounded-2xl");
    bubble?.classList.add("dialogue-line-active", "ring-2", "ring-rose-400");
    bubble?.scrollIntoView({ behavior: "smooth", block: "nearest" });

    await playAudioOrTTS({
      audioPath: line.audio_path,
      text: line.zh,
      rate: state.speechRate,
      gender: line.gender,
    });

    bubble?.classList.remove("dialogue-line-active", "ring-2", "ring-rose-400");
    if (state.playbackToken !== token) return;
    await new Promise((r) => setTimeout(r, 300));
  }

  if (state.playbackToken === token) {
    state.playingDialogueId = null;
    updateDialoguePlayButtons();
  }
}

// ---------------------------------------------------------------------------
// Tab 3: Ngữ pháp & Mẹo (Tiểu Ngữ)
// ---------------------------------------------------------------------------

function renderGrammarNotes() {
  const container = $("grammar-container");
  const notes = state.lessonDetail?.grammar_notes || [];
  if (notes.length === 0) {
    container.innerHTML = `<p class="text-sm text-slate-400">Chưa có ghi chú ngữ pháp hoặc mẹo cho bài này.</p>`;
    return;
  }

  container.innerHTML = notes
    .map((note) => {
      const isTip = note.note_type === "tip";
      const cardStyle = isTip
        ? "border-amber-200 bg-amber-50/40"
        : "border-indigo-200 bg-indigo-50/30";
      const badgeStyle = isTip
        ? "bg-amber-100 text-amber-900"
        : "bg-indigo-100 text-indigo-800";
      const badgeLabel = isTip ? "Tiểu Ngữ giúp sức (Mẹo)" : "Lớp học Tiểu Ngữ (Ngữ pháp)";

      const examplesHtml = (note.examples || [])
        .map(
          (ex) => `
          <button type="button" data-speak-zh="${escapeHtml(ex.zh)}"
            class="grammar-ex-btn w-full text-left p-3 rounded-xl bg-white hover:bg-rose-50/50 border border-slate-200/80 hover:border-rose-300 transition flex items-center justify-between gap-3">
            <div>
              <p class="font-zh text-base font-semibold text-slate-900">${escapeHtml(ex.zh)}</p>
              <p class="text-xs text-rose-600 font-medium mt-0.5">${escapeHtml(ex.pinyin || "")}</p>
              <p class="text-xs text-slate-600 mt-0.5">${escapeHtml(ex.vi || "")}</p>
            </div>
            <span class="p-2 rounded-full bg-rose-50 text-rose-600 shrink-0" title="Bấm để nghe">
              <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" d="M15.536 8.464a5 5 0 010 7.072M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z" />
              </svg>
            </span>
          </button>
        `
        )
        .join("");

      return `
        <article class="rounded-2xl border ${cardStyle} p-5 space-y-3">
          <div class="flex flex-wrap items-center gap-2">
            <span class="px-2.5 py-0.5 rounded-full text-xs font-semibold ${badgeStyle}">${badgeLabel}</span>
            ${note.title_zh ? `<span class="font-zh text-sm font-semibold text-slate-700">${escapeHtml(note.title_zh)}</span>` : ""}
          </div>
          <h3 class="text-lg font-bold text-slate-900">${escapeHtml(note.title_vi)}</h3>
          <p class="text-sm text-slate-700 leading-relaxed whitespace-pre-line">${escapeHtml(note.explanation_vi)}</p>
          ${
            examplesHtml
              ? `<div class="pt-2 space-y-2">
                  <p class="text-xs font-semibold uppercase tracking-wider text-slate-400">Ví dụ (bấm vào câu để nghe phát âm)</p>
                  ${examplesHtml}
                </div>`
              : ""
          }
        </article>
      `;
    })
    .join("");

  container.querySelectorAll(".grammar-ex-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      stopAllAudio();
      playAudioOrTTS({ audioPath: null, text: btn.dataset.speakZh, rate: state.speechRate });
    });
  });
}

// ---------------------------------------------------------------------------
// Tab 4: Luyện tập (MCQ & Fill Blank)
// ---------------------------------------------------------------------------

function normalizeAnswer(str) {
  return String(str || "")
    .trim()
    .replace(/\s+/g, "")
    .replace(/[！!。.?？,，]/g, "");
}

function renderExercises() {
  const container = $("exercises-container");
  const exercises = state.lessonDetail?.exercises || [];
  const scoreBanner = $("exercise-score-banner");
  const actions = $("exercises-actions");

  if (exercises.length === 0) {
    container.innerHTML = `<p class="text-sm text-slate-400">Chưa có bài tập cho bài học này.</p>`;
    scoreBanner.classList.add("hidden");
    actions.classList.add("hidden");
    return;
  }

  actions.classList.remove("hidden");

  let correctCount = 0;

  container.innerHTML = exercises
    .map((ex, idx) => {
      const q = ex.question || {};
      const userAns = state.exerciseAnswers[ex.id] ?? "";
      const isCorrect =
        state.exerciseSubmitted &&
        normalizeAnswer(userAns) === normalizeAnswer(q.answer);
      if (isCorrect) correctCount += 1;

      let borderCls = "border-slate-200 bg-white";
      if (state.exerciseSubmitted) {
        borderCls = isCorrect
          ? "border-emerald-300 bg-emerald-50/40"
          : "border-rose-300 bg-rose-50/40";
      }

      let inputHtml = "";
      if (ex.ex_type === "mcq" && Array.isArray(q.options) && q.options.length > 0) {
        inputHtml = `
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5 mt-3">
            ${q.options
              .map((opt) => {
                const selected = userAns === opt;
                let optCls = selected
                  ? "border-rose-500 bg-rose-50 text-rose-800 font-semibold"
                  : "border-slate-200 bg-white hover:bg-slate-50 text-slate-800";

                if (state.exerciseSubmitted) {
                  if (normalizeAnswer(opt) === normalizeAnswer(q.answer)) {
                    optCls = "border-emerald-500 bg-emerald-100 text-emerald-900 font-bold";
                  } else if (selected && !isCorrect) {
                    optCls = "border-rose-500 bg-rose-100 text-rose-900 line-through";
                  }
                }

                return `
                  <button type="button" data-ex-id="${ex.id}" data-opt="${escapeHtml(opt)}"
                    ${state.exerciseSubmitted ? "disabled" : ""}
                    class="ex-mcq-opt font-zh text-left px-4 py-3 rounded-xl border text-base transition ${optCls}">
                    ${escapeHtml(opt)}
                  </button>`;
              })
              .join("")}
          </div>`;
      } else {
        inputHtml = `
          <div class="mt-3 flex flex-wrap items-center gap-2">
            <input type="text" data-ex-id="${ex.id}" value="${escapeHtml(userAns)}"
              ${state.exerciseSubmitted ? "disabled" : ""}
              placeholder="Nhập đáp án chữ Hán..."
              class="ex-fill-input font-zh w-full sm:w-72 px-4 py-2.5 rounded-xl border border-slate-300 bg-white text-base focus:outline-none focus:ring-2 focus:ring-rose-500/30 focus:border-rose-500 disabled:bg-slate-100" />
            ${q.pinyin ? `<span class="text-xs text-slate-500">${escapeHtml(q.pinyin)}</span>` : ""}
          </div>`;
      }

      const feedbackHtml = state.exerciseSubmitted
        ? `
          <div class="mt-3 pt-3 border-t ${isCorrect ? "border-emerald-200" : "border-rose-200"} text-sm space-y-1">
            <p class="font-semibold ${isCorrect ? "text-emerald-700" : "text-rose-700"}">
              ${isCorrect ? "✓ Chính xác!" : `✗ Chưa đúng — Đáp án đúng: `}
              ${!isCorrect ? `<span class="font-zh font-bold text-slate-900">${escapeHtml(q.answer)}</span>` : ""}
            </p>
            ${q.explanation_vi ? `<p class="text-xs text-slate-600">${escapeHtml(q.explanation_vi)}</p>` : ""}
          </div>`
        : "";

      return `
        <div class="rounded-2xl border ${borderCls} p-5 transition">
          <div class="flex items-center gap-2 mb-1.5">
            <span class="text-xs font-bold px-2 py-0.5 rounded-md bg-slate-100 text-slate-600">Câu ${idx + 1}</span>
            <span class="text-xs text-slate-400">${ex.ex_type === "mcq" ? "Trắc nghiệm" : "Điền vào chỗ trống"}</span>
          </div>
          <p class="text-sm font-medium text-slate-800">${escapeHtml(q.prompt_vi || "")}</p>
          ${q.prompt_zh ? `<p class="font-zh text-lg font-bold text-slate-900 mt-1">${escapeHtml(q.prompt_zh)}</p>` : ""}
          ${ex.ex_type === "mcq" && q.pinyin ? `<p class="text-xs text-slate-500 mt-0.5">${escapeHtml(q.pinyin)}</p>` : ""}
          ${inputHtml}
          ${feedbackHtml}
        </div>`;
    })
    .join("");

  if (state.exerciseSubmitted) {
    const pct = Math.round((correctCount / exercises.length) * 100);
    scoreBanner.classList.remove("hidden");
    scoreBanner.className =
      pct >= 80
        ? "rounded-xl p-4 border border-emerald-200 bg-emerald-50 text-emerald-900 flex flex-wrap items-center justify-between gap-3"
        : "rounded-xl p-4 border border-amber-200 bg-amber-50 text-amber-900 flex flex-wrap items-center justify-between gap-3";
    $("exercise-score-title").textContent = `Kết quả: ${correctCount}/${exercises.length} câu đúng (${pct}%)`;
    $("exercise-score-sub").textContent =
      pct === 100 ? "Tuyệt vời! Bạn đã nắm vững toàn bộ kiến thức bài học." : "Xem giải thích bên dưới và bấm Làm lại để củng cố nhé.";
  } else {
    scoreBanner.classList.add("hidden");
  }

  container.querySelectorAll(".ex-mcq-opt").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (state.exerciseSubmitted) return;
      state.exerciseAnswers[Number(btn.dataset.exId)] = btn.dataset.opt;
      renderExercises();
    });
  });

  container.querySelectorAll(".ex-fill-input").forEach((inp) => {
    inp.addEventListener("input", (e) => {
      state.exerciseAnswers[Number(inp.dataset.exId)] = e.target.value;
    });
  });
}

// ---------------------------------------------------------------------------
// SRS Review Mode ("Ôn tập hôm nay")
// ---------------------------------------------------------------------------

async function openSrsMode() {
  stopAllAudio();
  state.viewMode = "srs";
  $("lesson-view").classList.add("hidden");
  $("srs-view").classList.remove("hidden");
  $("srs-view").classList.add("flex");
  renderSidebarLessons();

  const data = await apiFetch("/api/srs/due");
  state.srsDueItems = data.items || [];
  state.srsIndex = 0;
  state.srsFlipped = false;
  $("srs-view-subtitle").textContent = `Ngày ${data.today} • Có ${data.due_count} từ vựng đến hạn ôn tập`;
  renderSrsDeckCard();
}

function switchToLessonView() {
  state.viewMode = "lesson";
  $("srs-view").classList.add("hidden");
  $("srs-view").classList.remove("flex");
  $("lesson-view").classList.remove("hidden");
  renderSidebarLessons();
}

function renderSrsDeckCard() {
  const emptyEl = $("srs-empty-state");
  const deckEl = $("srs-active-deck");

  if (state.srsDueItems.length === 0) {
    emptyEl.classList.remove("hidden");
    deckEl.classList.add("hidden");
    return;
  }

  emptyEl.classList.add("hidden");
  deckEl.classList.remove("hidden");

  if (state.srsIndex >= state.srsDueItems.length) {
    state.srsIndex = 0;
  }

  const item = state.srsDueItems[state.srsIndex];
  $("srs-deck-progress").textContent = `Còn ${state.srsDueItems.length} từ cần ôn hôm nay`;
  $("srs-deck-source").textContent = `Bài ${item.lesson_no}: ${item.lesson_title_zh}`;

  $("srs-card-inner").classList.toggle("is-flipped", state.srsFlipped);
  $("srs-hanzi").textContent = item.hanzi;
  $("srs-back-hanzi").textContent = item.hanzi;
  $("srs-pinyin").textContent = item.pinyin;
  $("srs-pos").textContent = item.pos || "Từ mới";
  $("srs-hanviet").textContent = item.han_viet ? `Hán Việt: ${item.han_viet}` : "";
  $("srs-meaning").textContent = item.meaning_vi;
}

async function rateSrsDeckCard(quality) {
  const item = state.srsDueItems[state.srsIndex];
  if (!item) return;

  try {
    const res = await apiFetch("/api/srs/review", {
      method: "POST",
      body: JSON.stringify({ vocab_id: item.id, quality }),
    });

    if (quality === 0) {
      // Quên -> đẩy xuống cuối hàng đợi để ôn lại trong hôm nay
      const [moved] = state.srsDueItems.splice(state.srsIndex, 1);
      moved.srs = res.srs;
      state.srsDueItems.push(moved);
      showToast(`${item.hanzi}: Đã đưa xuống cuối danh sách để ôn lại hôm nay.`);
    } else {
      state.srsDueItems.splice(state.srsIndex, 1);
      showToast(`${item.hanzi}: Lịch ôn tiếp theo ${res.srs.next_review_date}`);
    }

    state.srsFlipped = false;
    renderSrsDeckCard();
    await Promise.all([refreshSrsDueBadge(), loadBookLessons(state.currentBookId)]);
  } catch (err) {
    console.error(err);
    showToast("Lỗi khi cập nhật SRS.");
  }
}

// ---------------------------------------------------------------------------
// Tab Switching & Event Listeners
// ---------------------------------------------------------------------------

function switchTab(tabName) {
  stopAllAudio();
  if (state.activeTab === "paper" && tabName !== "paper") {
    stopPaperCamera();
  }
  state.activeTab = tabName;

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.classList.toggle("border-rose-600", active);
    btn.classList.toggle("text-rose-600", active);
    btn.classList.toggle("font-semibold", active);
    btn.classList.toggle("border-transparent", !active);
    btn.classList.toggle("text-slate-500", !active);
    btn.classList.toggle("font-medium", !active);
  });

  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("hidden", panel.id !== `tab-${tabName}`);
  });

  if (tabName === "paper") {
    renderPaperTargetCard();
    loadHwSettings();
    loadHwHistory();
    refreshCameraDevices();
  }
}

function bindEvents() {
  // Book selector
  $("book-select").addEventListener("change", async (e) => {
    const bookId = Number(e.target.value);
    if (!bookId) return;
    state.currentBookId = bookId;
    switchToLessonView();
    await loadBookLessons(bookId);
    if (state.lessons.length > 0) {
      await loadLesson(state.lessons[0].id);
    }
  });

  // Objectives toggle
  $("btn-toggle-objectives").addEventListener("click", () => {
    $("lesson-objectives-box").classList.toggle("hidden");
  });

  // Tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Vocab text_no filters
  document.querySelectorAll(".vocab-filter-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyVocabFilter(btn.dataset.textFilter));
  });

  // Flashcard flip & navigation
  const flipCard = () => {
    state.isFlipped = !state.isFlipped;
    $("flashcard-inner").classList.toggle("is-flipped", state.isFlipped);
  };

  $("flashcard-stage").addEventListener("click", (e) => {
    if (e.target.closest(".speak-btn")) return;
    flipCard();
  });
  $("btn-fc-flip").addEventListener("click", flipCard);

  $("btn-fc-prev").addEventListener("click", () => {
    if (state.filteredVocab.length === 0) return;
    state.vocabIndex = (state.vocabIndex - 1 + state.filteredVocab.length) % state.filteredVocab.length;
    state.isFlipped = false;
    renderCurrentFlashcard();
  });

  $("btn-fc-next").addEventListener("click", () => {
    if (state.filteredVocab.length === 0) return;
    state.vocabIndex = (state.vocabIndex + 1) % state.filteredVocab.length;
    state.isFlipped = false;
    renderCurrentFlashcard();
  });

  // Speak current flashcard
  const speakCurrentVocab = (e) => {
    e.stopPropagation();
    const item = state.filteredVocab[state.vocabIndex];
    if (!item) return;
    stopAllAudio();
    playAudioOrTTS({ audioPath: item.audio_path, text: item.hanzi, rate: 0.95 });
  };
  $("fc-speak-front").addEventListener("click", speakCurrentVocab);
  $("fc-speak-back").addEventListener("click", speakCurrentVocab);

  // SRS rate buttons in Vocab tab
  document.querySelectorAll(".srs-rate-btn").forEach((btn) => {
    btn.addEventListener("click", () => submitVocabSrsRating(Number(btn.dataset.quality)));
  });

  // Hanzi Writer controls
  $("btn-hw-animate").addEventListener("click", animateAllHanzi);
  $("btn-hw-quiz").addEventListener("click", startHanziQuiz);
  $("btn-hw-outline").addEventListener("click", () => {
    state.showOutline = !state.showOutline;
    $("btn-hw-outline").textContent = state.showOutline ? "Ẩn nét mờ" : "Hiện nét mờ";
    state.writers.forEach(({ writer }) => {
      if (state.showOutline) writer.showOutline();
      else writer.hideOutline();
    });
  });

  // Dialogue toggles & speed
  $("toggle-pinyin").addEventListener("change", (e) => {
    state.showPinyin = e.target.checked;
    document.querySelectorAll(".dialogue-pinyin").forEach((el) => el.classList.toggle("hidden", !state.showPinyin));
  });
  $("toggle-vi").addEventListener("change", (e) => {
    state.showVi = e.target.checked;
    document.querySelectorAll(".dialogue-vi").forEach((el) => el.classList.toggle("hidden", !state.showVi));
  });
  document.querySelectorAll(".rate-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.speechRate = Number(btn.dataset.rate);
      document.querySelectorAll(".rate-btn").forEach((b) => {
        const active = b === btn;
        b.className = active
          ? "rate-btn px-2.5 py-1 rounded-md text-xs font-semibold bg-rose-600 text-white"
          : "rate-btn px-2.5 py-1 rounded-md text-xs font-semibold text-slate-600 hover:bg-slate-100";
      });
    });
  });

  // Exercise submit & reset
  $("btn-ex-submit").addEventListener("click", () => {
    state.exerciseSubmitted = true;
    renderExercises();
  });
  const resetExercises = () => {
    state.exerciseAnswers = {};
    state.exerciseSubmitted = false;
    renderExercises();
  };
  $("btn-ex-reset").addEventListener("click", resetExercises);
  $("btn-ex-reset-top").addEventListener("click", resetExercises);

  // SRS Mode buttons
  $("btn-srs-mode").addEventListener("click", openSrsMode);
  $("btn-exit-srs").addEventListener("click", switchToLessonView);
  $("btn-srs-go-lesson").addEventListener("click", switchToLessonView);

  $("srs-card-stage").addEventListener("click", (e) => {
    if (e.target.closest("button")) return;
    state.srsFlipped = !state.srsFlipped;
    $("srs-card-inner").classList.toggle("is-flipped", state.srsFlipped);
  });

  const speakCurrentSrs = (e) => {
    e.stopPropagation();
    const item = state.srsDueItems[state.srsIndex];
    if (!item) return;
    stopAllAudio();
    playAudioOrTTS({ audioPath: item.audio_path, text: item.hanzi, rate: 0.95 });
  };
  $("srs-speak-front").addEventListener("click", speakCurrentSrs);
  $("srs-speak-back").addEventListener("click", speakCurrentSrs);

  document.querySelectorAll(".srs-deck-rate-btn").forEach((btn) => {
    btn.addEventListener("click", () => rateSrsDeckCard(Number(btn.dataset.srsQuality)));
  });

  // Keyboard shortcuts (Space để lật, Left/Right chuyển từ)
  document.addEventListener("keydown", (e) => {
    const tag = (e.target?.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;

    if (state.viewMode === "srs" && state.srsDueItems.length > 0) {
      if (e.code === "Space") {
        e.preventDefault();
        state.srsFlipped = !state.srsFlipped;
        $("srs-card-inner").classList.toggle("is-flipped", state.srsFlipped);
      }
      return;
    }

    if (state.viewMode === "lesson" && state.activeTab === "vocab") {
      if (e.code === "Space") {
        e.preventDefault();
        flipCard();
      } else if (e.code === "ArrowLeft") {
        e.preventDefault();
        $("btn-fc-prev").click();
      } else if (e.code === "ArrowRight") {
        e.preventDefault();
        $("btn-fc-next").click();
      }
    } else if (state.viewMode === "lesson" && state.activeTab === "paper") {
      const modalOpen = !$("ai-settings-modal")?.classList.contains("hidden");
      if (!modalOpen && e.code === "Enter") {
        e.preventDefault();
        captureAndEvaluatePaper();
      }
    }
  });
}

// ---------------------------------------------------------------------------
// Tab 5: Viết giấy qua Camera (AI Chấm chữ — Gemini Vision & Ollama Local)
// ---------------------------------------------------------------------------

function getPaperVocabList() {
  return state.lessonDetail?.vocab || [];
}

function getCurrentPaperVocab() {
  const list = getPaperVocabList();
  if (list.length === 0) return null;
  if (state.paperVocabIndex >= list.length) state.paperVocabIndex = 0;
  if (state.paperVocabIndex < 0) state.paperVocabIndex = list.length - 1;
  return list[state.paperVocabIndex];
}

function renderPaperTargetCard() {
  const card = $("paper-target-card");
  if (!card) return;

  if (state.paperMode === "free") {
    card.classList.add("hidden");
    return;
  }

  card.classList.remove("hidden");
  const list = getPaperVocabList();
  const select = $("paper-vocab-select");
  if (select) {
    select.innerHTML = list
      .map(
        (v, idx) =>
          `<option value="${idx}">${idx + 1}. ${escapeHtml(v.hanzi)} (${escapeHtml(v.pinyin)})</option>`
      )
      .join("");
    select.value = String(state.paperVocabIndex);
  }

  const item = getCurrentPaperVocab();
  if (!item) {
    $("paper-target-hanzi").textContent = "—";
    $("paper-target-pinyin").textContent = "";
    $("paper-target-meaning").textContent = "Chưa có từ mới.";
    return;
  }

  $("paper-target-hanzi").textContent = item.hanzi;
  $("paper-target-pinyin").textContent = item.pinyin;
  $("paper-target-hanviet").textContent = item.han_viet ? `Hán Việt: ${item.han_viet}` : "Hán Việt: —";
  $("paper-target-meaning").textContent = item.meaning_vi;

  const hideHanzi = state.paperMode === "memory" && !state.paperPeeked;
  $("btn-paper-peek")?.classList.toggle("hidden", !hideHanzi);
  $("paper-mode-hint").textContent =
    state.paperMode === "memory"
      ? "Chế độ kiểm tra trí nhớ: Nghe phát âm / nhìn nghĩa rồi tự viết ra giấy để AI kiểm tra xem bạn có quên bài không!"
      : "Đặt chữ vừa viết trên giấy vào khung ô mễ đỏ rồi bấm 'Chấm chữ ngay' hoặc nhấn Enter.";
}

function setPaperMode(mode) {
  state.paperMode = mode;
  state.paperPeeked = false;
  document.querySelectorAll(".paper-mode-btn").forEach((btn) => {
    const active = btn.dataset.paperMode === mode;
    btn.className = active
      ? "paper-mode-btn px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 text-white"
      : "paper-mode-btn px-3 py-1.5 rounded-lg text-xs font-medium bg-white border border-slate-200 text-slate-700 hover:bg-slate-100";
  });
  renderPaperTargetCard();
}

function updateVideoTransform() {
  const video = $("paper-video");
  if (!video) return;
  const scaleX = state.paperMirror ? -1 : 1;
  video.style.transform = `scaleX(${scaleX}) rotate(${state.paperRotate}deg)`;
  const rotBtn = $("btn-cam-rotate");
  if (rotBtn) rotBtn.textContent = `↻ ${state.paperRotate}°`;
  const mirBtn = $("btn-cam-mirror");
  if (mirBtn) {
    mirBtn.classList.toggle("bg-rose-50", state.paperMirror);
    mirBtn.classList.toggle("border-rose-300", state.paperMirror);
    mirBtn.classList.toggle("text-rose-700", state.paperMirror);
  }
}

async function refreshCameraDevices() {
  if (!navigator.mediaDevices?.enumerateDevices) return;
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    const cams = devices.filter((d) => d.kind === "videoinput");
    const sel = $("paper-camera-select");
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML =
      cams.length === 0
        ? `<option value="">Không tìm thấy Webcam</option>`
        : cams
            .map(
              (c, idx) =>
                `<option value="${escapeHtml(c.deviceId)}">${escapeHtml(c.label || `Webcam ${idx + 1}`)}</option>`
            )
            .join("");
    if (prev && cams.some((c) => c.deviceId === prev)) {
      sel.value = prev;
    }
  } catch (err) {
    console.error("enumerateDevices failed:", err);
  }
}

function stopPaperCamera() {
  if (state.paperStream) {
    state.paperStream.getTracks().forEach((t) => t.stop());
    state.paperStream = null;
  }
  const video = $("paper-video");
  if (video) {
    video.srcObject = null;
    video.classList.add("hidden");
  }
  $("paper-cam-placeholder")?.classList.remove("hidden");
  $("paper-guide-overlay")?.classList.add("hidden");
  const btn = $("btn-cam-toggle");
  if (btn) {
    btn.textContent = "Bật Camera";
    btn.className = "px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold transition";
  }
}

async function startPaperCamera(deviceId = "") {
  if (!navigator.mediaDevices?.getUserMedia) {
    showToast("Trình duyệt này không hỗ trợ truy cập Camera.");
    return;
  }
  stopPaperCamera();
  try {
    const videoConstraints = {
      width: { ideal: 1280 },
      height: { ideal: 960 },
      ...(deviceId ? { deviceId: { exact: deviceId } } : {}),
    };
    const stream = await navigator.mediaDevices.getUserMedia({ video: videoConstraints, audio: false });
    state.paperStream = stream;
    const video = $("paper-video");
    video.srcObject = stream;
    await video.play();
    video.classList.remove("hidden");
    $("paper-cam-placeholder")?.classList.add("hidden");
    $("paper-guide-overlay")?.classList.remove("hidden");
    updateVideoTransform();

    const btn = $("btn-cam-toggle");
    if (btn) {
      btn.textContent = "Tắt Camera";
      btn.className = "px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold transition";
    }
    await refreshCameraDevices();
  } catch (err) {
    console.error("startPaperCamera failed:", err);
    showToast("Không mở được Camera. Hãy kiểm tra quyền truy cập Webcam trên Windows.");
  }
}

function captureCroppedCanvasDataUrl() {
  const video = $("paper-video");
  if (!video || !state.paperStream || !video.videoWidth || !video.videoHeight) {
    return null;
  }
  const vw = video.videoWidth;
  const vh = video.videoHeight;
  const cropSide = Math.round(Math.min(vw, vh) * 0.72);
  const sx = Math.round((vw - cropSide) / 2);
  const sy = Math.round((vh - cropSide) / 2);

  const outSize = 576;
  const canvas = $("paper-capture-canvas");
  canvas.width = outSize;
  canvas.height = outSize;
  const ctx = canvas.getContext("2d");
  ctx.save();
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, outSize, outSize);
  ctx.translate(outSize / 2, outSize / 2);
  if (state.paperMirror) ctx.scale(-1, 1);
  if (state.paperRotate) ctx.rotate((state.paperRotate * Math.PI) / 180);
  ctx.drawImage(video, sx, sy, cropSide, cropSide, -outSize / 2, -outSize / 2, outSize, outSize);
  ctx.restore();
  return canvas.toDataURL("image/jpeg", 0.88);
}

async function evaluateImageBase64(dataUrl) {
  if (state.paperEvaluating) return;
  state.paperEvaluating = true;
  const evalBtn = $("btn-paper-evaluate");
  if (evalBtn) {
    evalBtn.disabled = true;
    evalBtn.textContent = "⏳ AI đang phân tích nét chữ...";
  }

  const vocab = state.paperMode === "free" ? null : getCurrentPaperVocab();
  try {
    const res = await apiFetch("/api/handwriting/evaluate", {
      method: "POST",
      body: JSON.stringify({
        image_base64: dataUrl,
        vocab_id: vocab ? vocab.id : null,
        target_hanzi: vocab ? vocab.hanzi : "",
        target_pinyin: vocab ? vocab.pinyin : "",
        target_meaning_vi: vocab ? vocab.meaning_vi : "",
        memory_mode: state.paperMode === "memory",
      }),
    });
    renderPaperEvaluationResult(res.evaluation, dataUrl, vocab);
    loadHwHistory();
  } catch (err) {
    console.error("evaluatePaper failed:", err);
    let msg = err.message || "Lỗi khi chấm chữ.";
    try {
      const jsonPart = msg.replace(/^HTTP \d+:\s*/, "");
      const parsed = JSON.parse(jsonPart);
      if (parsed.detail) msg = parsed.detail;
    } catch (_) {}
    showToast(msg);
  } finally {
    state.paperEvaluating = false;
    if (evalBtn) {
      evalBtn.disabled = false;
      evalBtn.textContent = "📸 Chấm chữ ngay (Enter)";
    }
  }
}

async function captureAndEvaluatePaper() {
  const dataUrl = captureCroppedCanvasDataUrl();
  if (!dataUrl) {
    showToast("Hãy bấm 'Bật Camera' trước (hoặc bấm 'Tải ảnh lên' để chọn ảnh giấy viết).");
    return;
  }
  await evaluateImageBase64(dataUrl);
}

function renderPaperEvaluationResult(ev, previewUrl, vocab) {
  $("paper-result-empty")?.classList.add("hidden");
  $("paper-result-card")?.classList.remove("hidden");

  $("paper-preview-img").src = previewUrl;
  $("paper-recognized-hanzi").textContent = ev.recognized_hanzi || "—";
  $("paper-beauty-score").textContent = `${ev.beauty_score}/10`;
  $("paper-beauty-label").textContent = ev.beauty_label || "";
  $("paper-provider-used").textContent = ev.provider_used || "";

  const pct = Math.max(0, Math.min(100, ev.beauty_score * 10));
  const bar = $("paper-beauty-bar");
  bar.style.width = `${pct}%`;
  bar.className =
    ev.beauty_score >= 7
      ? "h-full bg-emerald-500 rounded-full transition-all"
      : ev.beauty_score >= 5
      ? "h-full bg-amber-500 rounded-full transition-all"
      : "h-full bg-rose-500 rounded-full transition-all";

  const badge = $("paper-verdict-badge");
  if (ev.is_blank_or_unreadable) {
    badge.textContent = "CHƯA ĐỌC ĐƯỢC CHỮ";
    badge.className = "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-100 text-amber-800";
  } else if (ev.is_correct) {
    badge.textContent = "✓ VIẾT ĐÚNG CHỮ";
    badge.className = "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800";
  } else {
    badge.textContent = "✗ SAI CHỮ / CẦN ÔN LẠI";
    badge.className = "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-rose-100 text-rose-800";
  }

  // Nhận xét trí nhớ / Quên bài
  const memBox = $("paper-memory-box");
  if (ev.forgotten_assessment) {
    memBox.className = "rounded-xl border border-rose-200 bg-rose-50/70 text-rose-900 p-3.5 text-xs space-y-1";
    $("paper-memory-title").textContent = "⚠ Nhận xét ôn bài: Có dấu hiệu quên mặt chữ / nhầm bộ thủ";
  } else if (ev.is_blank_or_unreadable) {
    memBox.className = "rounded-xl border border-amber-200 bg-amber-50/70 text-amber-900 p-3.5 text-xs space-y-1";
    $("paper-memory-title").textContent = "💡 Gợi ý chụp rõ hơn";
  } else {
    memBox.className = "rounded-xl border border-emerald-200 bg-emerald-50/60 text-emerald-900 p-3.5 text-xs space-y-1";
    $("paper-memory-title").textContent = "✓ Nhận xét ôn bài: Bạn nhớ tốt mặt chữ này!";
  }
  $("paper-memory-comment").textContent = ev.memory_comment_vi || "—";

  // Lỗi nét
  const issuesWrap = $("paper-issues-wrap");
  const issuesList = $("paper-issues-list");
  if (Array.isArray(ev.stroke_issues) && ev.stroke_issues.length > 0) {
    issuesWrap.classList.remove("hidden");
    issuesList.innerHTML = ev.stroke_issues.map((i) => `<li>${escapeHtml(i)}</li>`).join("");
  } else {
    issuesWrap.classList.add("hidden");
  }

  // Gợi ý viết đẹp hơn
  const tipsWrap = $("paper-tips-wrap");
  if (ev.improvement_tips_vi) {
    tipsWrap.classList.remove("hidden");
    $("paper-tips-text").textContent = ev.improvement_tips_vi;
  } else {
    tipsWrap.classList.add("hidden");
  }

  // Nút SRS gợi ý
  const srsBar = $("paper-srs-bar");
  srsBar.classList.toggle("hidden", !vocab);
  document.querySelectorAll(".paper-srs-btn").forEach((btn) => {
    const q = Number(btn.dataset.paperSrs);
    const isRecommended = q === ev.suggested_srs_quality;
    btn.classList.toggle("ring-2", isRecommended);
    btn.classList.toggle("ring-slate-900", isRecommended);
  });
}

async function loadHwSettings() {
  try {
    const s = await apiFetch("/api/handwriting/settings");
    state.aiSettings = s;
    const badge = $("paper-ai-badge");
    if (badge) {
      badge.textContent = s.ai_provider === "ollama" ? "Ollama" : "Gemini";
    }
    return s;
  } catch (err) {
    console.error("loadHwSettings failed:", err);
    return null;
  }
}

async function openAiSettingsModal() {
  const s = (await loadHwSettings()) || {
    ai_provider: "gemini",
    gemini_model: "gemini-2.5-flash",
    has_gemini_key: false,
    gemini_key_masked: "",
    ollama_url: "http://localhost:11434",
    ollama_model: "qwen2.5vl:7b",
  };

  document.querySelectorAll('input[name="ai-provider"]').forEach((r) => {
    r.checked = r.value === s.ai_provider;
  });
  toggleAiProviderFields(s.ai_provider);

  $("cfg-gemini-key").value = "";
  $("cfg-gemini-key").placeholder = s.has_gemini_key
    ? `Đã lưu key (${s.gemini_key_masked}) — để trống để giữ nguyên`
    : "Dán Gemini API Key (AIza...)";
  $("cfg-gemini-model").value = s.gemini_model || "gemini-2.5-flash";
  $("cfg-ollama-url").value = s.ollama_url || "http://localhost:11434";
  $("cfg-ollama-model").value = s.ollama_model || "qwen2.5vl:7b";

  $("ai-settings-modal")?.classList.remove("hidden");
}

function toggleAiProviderFields(provider) {
  $("ai-cfg-gemini")?.classList.toggle("hidden", provider !== "gemini");
  $("ai-cfg-ollama")?.classList.toggle("hidden", provider !== "ollama");
}

async function saveAiSettings() {
  const provider = document.querySelector('input[name="ai-provider"]:checked')?.value || "gemini";
  const keyInput = $("cfg-gemini-key").value.trim();
  const payload = {
    ai_provider: provider,
    gemini_model: $("cfg-gemini-model").value.trim() || "gemini-2.5-flash",
    ollama_url: $("cfg-ollama-url").value.trim() || "http://localhost:11434",
    ollama_model: $("cfg-ollama-model").value.trim() || "qwen2.5vl:7b",
  };
  if (keyInput) {
    payload.gemini_api_key = keyInput;
  }

  try {
    const saved = await apiFetch("/api/handwriting/settings", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    state.aiSettings = saved;
    $("paper-ai-badge").textContent = saved.ai_provider === "ollama" ? "Ollama" : "Gemini";
    $("ai-settings-modal")?.classList.add("hidden");
    showToast(`Đã lưu cài đặt AI (${saved.ai_provider === "ollama" ? saved.ollama_model : saved.gemini_model})!`);
  } catch (err) {
    console.error("saveAiSettings failed:", err);
    showToast("Không thể lưu cài đặt AI.");
  }
}

async function scanOllamaModels() {
  const url = $("cfg-ollama-url").value.trim() || "http://localhost:11434";
  const listEl = $("cfg-ollama-models-list");
  listEl.innerHTML = `<span class="text-[11px] text-slate-400">Đang quét Ollama...</span>`;
  try {
    const res = await apiFetch(`/api/handwriting/ollama-models?url=${encodeURIComponent(url)}`);
    if (!res.ok || res.models.length === 0) {
      listEl.innerHTML = `<span class="text-[11px] text-amber-700">${escapeHtml(res.error || "Chưa có model nào trong Ollama.")}</span>`;
      return;
    }
    listEl.innerHTML = res.models
      .map(
        (m) =>
          `<button type="button" data-ollama-m="${escapeHtml(m)}" class="ollama-pick-btn px-2 py-1 rounded-md bg-slate-100 hover:bg-rose-100 text-slate-700 hover:text-rose-700 text-[11px] font-medium transition">${escapeHtml(m)}</button>`
      )
      .join("");
    listEl.querySelectorAll(".ollama-pick-btn").forEach((b) => {
      b.addEventListener("click", () => {
        $("cfg-ollama-model").value = b.dataset.ollamaM;
      });
    });
  } catch (err) {
    listEl.innerHTML = `<span class="text-[11px] text-rose-600">Không kết nối được tới Ollama.</span>`;
  }
}

async function loadHwHistory() {
  const wrap = $("paper-weak-words");
  if (!wrap) return;
  try {
    const data = await apiFetch("/api/handwriting/history");
    const weak = data.weak_words || [];
    if (weak.length === 0) {
      wrap.innerHTML = `<span class="text-xs text-slate-400">Chưa phát hiện chữ nào hay quên/viết sai. Cứ tiếp tục luyện viết nhé!</span>`;
      return;
    }
    wrap.innerHTML = weak
      .map(
        (w) => `
        <button type="button" data-weak-hanzi="${escapeHtml(w.target_hanzi)}"
          class="weak-word-chip inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white hover:bg-rose-50 border border-rose-200 text-xs transition shadow-2xs">
          <span class="font-zh text-base font-bold text-slate-900">${escapeHtml(w.target_hanzi)}</span>
          <span class="text-[11px] text-rose-600 font-semibold">sai ${w.mistake_count}/${w.attempts}</span>
          <span class="text-[10px] text-slate-400">(${w.avg_beauty}/10)</span>
        </button>`
      )
      .join("");

    wrap.querySelectorAll(".weak-word-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.weakHanzi;
        const list = getPaperVocabList();
        const idx = list.findIndex((v) => v.hanzi === target);
        if (idx >= 0) {
          state.paperVocabIndex = idx;
          state.paperPeeked = false;
          if (state.paperMode === "free") setPaperMode("guided");
          else renderPaperTargetCard();
          showToast(`Đã chọn lại từ "${target}" để luyện viết!`);
        } else {
          showToast(`Từ "${target}" thuộc bài khác — hãy mở bài chứa từ này để ôn nhé.`);
        }
      });
    });
  } catch (err) {
    console.error("loadHwHistory failed:", err);
  }
}

function bindPaperEvents() {
  document.querySelectorAll(".paper-mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => setPaperMode(btn.dataset.paperMode));
  });

  $("btn-paper-peek")?.addEventListener("click", () => {
    state.paperPeeked = true;
    renderPaperTargetCard();
  });

  $("btn-paper-speak")?.addEventListener("click", () => {
    const item = getCurrentPaperVocab();
    if (!item) return;
    stopAllAudio();
    playAudioOrTTS({ audioPath: item.audio_path, text: item.hanzi, rate: 0.9 });
  });

  $("btn-paper-prev")?.addEventListener("click", () => {
    const list = getPaperVocabList();
    if (list.length === 0) return;
    state.paperVocabIndex = (state.paperVocabIndex - 1 + list.length) % list.length;
    state.paperPeeked = false;
    renderPaperTargetCard();
  });

  $("btn-paper-next")?.addEventListener("click", () => {
    const list = getPaperVocabList();
    if (list.length === 0) return;
    state.paperVocabIndex = (state.paperVocabIndex + 1) % list.length;
    state.paperPeeked = false;
    renderPaperTargetCard();
  });

  $("paper-vocab-select")?.addEventListener("change", (e) => {
    state.paperVocabIndex = Number(e.target.value) || 0;
    state.paperPeeked = false;
    renderPaperTargetCard();
  });

  $("btn-cam-toggle")?.addEventListener("click", () => {
    if (state.paperStream) {
      stopPaperCamera();
    } else {
      startPaperCamera($("paper-camera-select")?.value || "");
    }
  });

  $("paper-camera-select")?.addEventListener("change", (e) => {
    if (state.paperStream) {
      startPaperCamera(e.target.value);
    }
  });

  $("btn-cam-mirror")?.addEventListener("click", () => {
    state.paperMirror = !state.paperMirror;
    updateVideoTransform();
  });

  $("btn-cam-rotate")?.addEventListener("click", () => {
    state.paperRotate = (state.paperRotate + 90) % 360;
    updateVideoTransform();
  });

  $("btn-paper-evaluate")?.addEventListener("click", captureAndEvaluatePaper);

  $("paper-file-input")?.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        evaluateImageBase64(reader.result);
      }
    };
    reader.readAsDataURL(file);
    e.target.value = "";
  });

  document.querySelectorAll(".paper-srs-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const vocab = getCurrentPaperVocab();
      if (!vocab) return;
      const quality = Number(btn.dataset.paperSrs);
      try {
        const res = await apiFetch("/api/srs/review", {
          method: "POST",
          body: JSON.stringify({ vocab_id: vocab.id, quality }),
        });
        vocab.srs = res.srs;
        showToast(`Đã lưu SRS cho "${vocab.hanzi}" → Ôn tiếp: ${res.srs.next_review_date}`);
        await Promise.all([refreshSrsDueBadge(), loadBookLessons(state.currentBookId)]);
      } catch (err) {
        showToast("Không thể lưu SRS.");
      }
    });
  });

  $("btn-refresh-hw-history")?.addEventListener("click", loadHwHistory);

  // AI Settings modal
  $("btn-open-ai-settings")?.addEventListener("click", openAiSettingsModal);
  const closeModal = () => $("ai-settings-modal")?.classList.add("hidden");
  $("btn-close-ai-settings")?.addEventListener("click", closeModal);
  $("btn-cancel-ai-settings")?.addEventListener("click", closeModal);
  $("ai-settings-modal")?.addEventListener("click", (e) => {
    if (e.target.id === "ai-settings-modal") closeModal();
  });
  document.querySelectorAll('input[name="ai-provider"]').forEach((r) => {
    r.addEventListener("change", () => toggleAiProviderFields(r.value));
  });
  $("btn-scan-ollama")?.addEventListener("click", scanOllamaModels);
  $("btn-save-ai-settings")?.addEventListener("click", saveAiSettings);
}

// ---------------------------------------------------------------------------
// Auto-Update UI Logic
// ---------------------------------------------------------------------------

async function checkForUpdates(manual = false) {
  const btn = $("btn-check-update");
  const prevText = btn ? btn.textContent : "";
  if (manual && btn) {
    btn.disabled = true;
    btn.textContent = "Đang kiểm tra...";
  }

  try {
    const info = await apiFetch("/api/update/check");
    if ($("app-version-label") && info.current_version) {
      $("app-version-label").textContent = `v${info.current_version}`;
    }

    const dot = $("update-dot");
    const banner = $("update-banner");

    if (info.has_update) {
      dot?.classList.remove("hidden");
      banner?.classList.remove("hidden");
      $("update-banner-title").textContent = `Có bản mới: v${info.latest_version}`;
      $("update-banner-changelog").textContent =
        info.changelog || "Có bài học hoặc tính năng mới từ GitHub.";
      if (manual) {
        showToast(`Đã có phiên bản mới v${info.latest_version}!`);
      }
    } else {
      dot?.classList.add("hidden");
      banner?.classList.add("hidden");
      if (manual) {
        showToast(info.message || `Bạn đang dùng bản mới nhất (v${info.current_version}).`);
      }
    }
  } catch (err) {
    console.error("Update check failed:", err);
    if (manual) {
      showToast("Không thể kiểm tra cập nhật lúc này.");
    }
  } finally {
    if (manual && btn) {
      btn.disabled = false;
      btn.textContent = prevText || "Kiểm tra cập nhật";
    }
  }
}

async function applyUpdateNow() {
  const btn = $("btn-apply-update");
  if (!btn) return;
  btn.disabled = true;
  btn.textContent = "Đang tải & cập nhật...";

  try {
    const res = await apiFetch("/api/update/apply", { method: "POST" });
    if (res.ok) {
      $("update-dot")?.classList.add("hidden");
      $("app-version-label").textContent = `v${res.updated_to}`;
      $("update-banner-title").textContent = `Đã cập nhật lên v${res.updated_to}!`;
      $("update-banner-changelog").textContent = res.restart_required
        ? "Có thay đổi ở máy chủ backend. Hãy đóng và mở lại HocTiengTrung.bat để áp dụng."
        : "Đã cập nhật bài học & giao diện mới. Hãy bấm tải lại trang (F5).";

      if (res.restart_required) {
        btn.textContent = "Đã xong (Hãy mở lại app)";
      } else {
        btn.disabled = false;
        btn.textContent = "Tải lại trang ngay";
        btn.onclick = () => window.location.reload();
      }
      showToast(res.message || `Cập nhật thành công lên v${res.updated_to}!`);
    } else {
      btn.disabled = false;
      btn.textContent = "Thử cập nhật lại";
      showToast(res.message || "Cập nhật thất bại.");
    }
  } catch (err) {
    console.error("Apply update failed:", err);
    btn.disabled = false;
    btn.textContent = "Thử cập nhật lại";
    showToast("Lỗi kết nối khi đang cập nhật.");
  }
}

// Init
document.addEventListener("DOMContentLoaded", () => {
  if ("speechSynthesis" in window) {
    window.speechSynthesis.getVoices();
  }
  bindEvents();
  bindPaperEvents();
  $("btn-check-update")?.addEventListener("click", () => checkForUpdates(true));
  $("btn-apply-update")?.addEventListener("click", applyUpdateNow);
  loadBooksAndInit();
  checkForUpdates(false);
});
