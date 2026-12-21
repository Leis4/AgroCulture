//! Точка входа Windows-приложения Fiduce Agro (логика — в lib.rs).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    fiduce_agro_lib::run();
}
