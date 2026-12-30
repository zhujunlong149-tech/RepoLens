// A standalone example for trying RepoLens without a private repository.
const key = "demo.notes";

function loadNotes() {
  const saved = localStorage.getItem(key);
  return saved ? JSON.parse(saved) : [];
}

function saveNote(title, text) {
  const notes = loadNotes();
  notes.push({ title: title.trim(), text });
  localStorage.setItem(key, JSON.stringify(notes));
}

function searchNotes(query) {
  const term = query.trim().toLowerCase();
  return loadNotes().filter(note =>
    note.title.toLowerCase().includes(term) ||
    note.text.toLowerCase().includes(term)
  );
}