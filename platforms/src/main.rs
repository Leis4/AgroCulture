//! Точка входа нативного приложения Fiduce Agro (логика — в lib.rs).

#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

fn main() {
    fiduce_agro_lib::run();
}
