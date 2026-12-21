//! Управление задачами: добавление, переключение, удаление, фильтры.

use crate::core::model::{State, Task};

pub const MAX_TASK_LEN: usize = 300;

fn next_id(state: &State, seed: u64) -> u64 {
    let max_existing = state.tasks.iter().map(|t| t.id).max().unwrap_or(0);
    let candidate = if seed == 0 { 1 } else { seed };
    candidate.max(max_existing + 1)
}

/// Добавляет задачу; возвращает id или None для пустого текста.
pub fn add_task(state: &mut State, text: &str, seed_id: u64) -> Option<u64> {
    let text = text.trim();
    if text.is_empty() {
        return None;
    }
    let truncated: String = text.chars().take(MAX_TASK_LEN).collect();
    let id = next_id(state, seed_id);
    state.tasks.push(Task {
        id,
        text: truncated,
        done: false,
        field_id: None,
        due: None,
        priority: None,
    });
    Some(id)
}

pub fn add_task_full(state: &mut State, task: Task, seed_id: u64) -> u64 {
    let id = next_id(state, if task.id == 0 { seed_id } else { task.id });
    state.tasks.push(Task { id, ..task });
    id
}

pub fn toggle_task(state: &mut State, id: u64) -> bool {
    if let Some(t) = state.tasks.iter_mut().find(|t| t.id == id) {
        t.done = !t.done;
        true
    } else {
        false
    }
}

pub fn delete_task(state: &mut State, id: u64) -> bool {
    let before = state.tasks.len();
    state.tasks.retain(|t| t.id != id);
    state.tasks.len() != before
}

pub fn open_tasks(state: &State) -> Vec<&Task> {
    state.tasks.iter().filter(|t| !t.done).collect()
}

pub fn tasks_for_field<'a>(state: &'a State, field_id: u64) -> Vec<&'a Task> {
    state.tasks
        .iter()
        .filter(|t| t.field_id == Some(field_id))
        .collect()
}
