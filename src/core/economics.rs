//! Экономическое ядро.
//!
//! `Revenue = Σ(Q × Price)`
//! `Cost = Σ(S × Cost_per_hectare + Fixed_cost)`
//! `Profit = Revenue − Cost`
//! `Profitability = Profit / Cost × 100%` (при Cost > 0)

use crate::core::model::Field;
use crate::core::scenarios::SCENARIOS;
use crate::core::yield_model::{average_yield, field_volume};
use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct Economics {
    /// Валовой сбор, т
    pub t: f64,
    /// Площадь, га
    pub a: f64,
    /// Средняя урожайность, т/га
    pub y: f64,
    /// Выручка, ₽
    pub r: f64,
    /// Затраты, ₽
    pub c: f64,
    /// Прибыль (разница), ₽
    pub p: f64,
    /// Рентабельность, % (0, если затраты нулевые — см. warnings)
    pub profitability: f64,
    /// Предупреждения экономического расчёта
    pub warnings: Vec<String>,
}

/// Экономика одного поля при сценарии.
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct FieldEconomics {
    pub revenue: f64,
    pub cost: f64,
    pub profit: f64,
    pub profitability: f64,
    pub warnings: Vec<String>,
}

fn non_negative(v: f64) -> f64 {
    if v.is_finite() {
        v.max(0.0)
    } else {
        0.0
    }
}

pub fn field_economics(f: &Field, scenario: f64) -> FieldEconomics {
    let volume = field_volume(f, scenario);
    let area = non_negative(f.area);
    let price = non_negative(f.price);
    let per_ha = non_negative(f.cost);
    let fixed = non_negative(f.fixed_cost);
    let revenue = volume * price;
    let cost = area * per_ha + fixed;
    let profit = revenue - cost;
    let mut warnings = Vec::new();
    let profitability = if cost > 0.0 {
        profit / cost * 100.0
    } else {
        if revenue > 0.0 {
            warnings.push(format!(
                "Поле «{}»: затраты равны нулю — рентабельность не определена.",
                f.name
            ));
        }
        0.0
    };
    FieldEconomics {
        revenue,
        cost,
        profit,
        profitability,
        warnings,
    }
}

/// Экономика хозяйства при сценарии.
pub fn farm_economics(fields: &[Field], scenario: f64) -> Economics {
    let mut e = Economics {
        t: 0.0,
        a: 0.0,
        y: 0.0,
        r: 0.0,
        c: 0.0,
        p: 0.0,
        profitability: 0.0,
        warnings: Vec::new(),
    };
    for f in fields {
        let volume = field_volume(f, scenario);
        let area = non_negative(f.area);
        let price = non_negative(f.price);
        let per_ha = non_negative(f.cost);
        let fixed = non_negative(f.fixed_cost);
        e.t += volume;
        e.a += area;
        e.r += volume * price;
        e.c += area * per_ha + fixed;
        for w in field_economics(f, scenario).warnings {
            e.warnings.push(w);
        }
    }
    e.p = e.r - e.c;
    e.y = average_yield(e.t, e.a);
    e.profitability = if e.c > 0.0 {
        e.p / e.c * 100.0
    } else {
        0.0
    };
    e
}

/// Все три сценария экономики хозяйства.
pub fn all_scenarios(fields: &[Field]) -> Vec<(&'static str, f64, Economics)> {
    SCENARIOS
        .iter()
        .map(|(n, k, _)| (*n, *k, farm_economics(fields, *k)))
        .collect()
}
