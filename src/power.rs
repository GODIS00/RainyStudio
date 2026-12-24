//! The battery: when to warn, when to save.
use serde_json::{Value, json};

use crate::link::Battery;

#[derive(Clone, Debug, PartialEq)]
pub struct Power {
    /// The battery in the header, in the hint of the tray, and whether they tell of charging
    pub indicator: bool,
    pub tray: bool,
    pub charging: bool,
    /// Seconds between two looks at the battery
    pub interval: u8,
    pub alerts: bool,
    /// Percent, 0: not used
    pub marks: [u8; 3],
    pub save: bool,
    /// Saving begins here
    pub threshold: u8,
    /// Brightness of the animations then, in percent
    pub limit: u8,
}

impl Default for Power {
    fn default() -> Self {
        Self { indicator: true, tray: true, charging: true, interval: 30, alerts: true, marks: [20, 10, 5], save: false, threshold: 20, limit: 40 }
    }
}

impl Power {
    pub fn read(data: &Value) -> Self {
        let usual = Self::default();
        let percent = |v: &Value, usual| v.as_u64().filter(|v| *v <= 100).map_or(usual, |v| v as u8);
        Self {
            indicator: data["indicator"] != false,
            tray: data["tray"] != false,
            charging: data["charging"] != false,
            interval: percent(&data["interval"], usual.interval).max(10),
            alerts: data["alerts"] != false,
            marks: std::array::from_fn(|i| percent(&data["marks"][i], usual.marks[i])),
            save: data["save"] == true,
            threshold: percent(&data["threshold"], usual.threshold).max(1),
            limit: percent(&data["limit"], usual.limit).max(1),
        }
    }

    pub fn json(&self) -> Value {
        json!({
            "indicator": self.indicator, "tray": self.tray, "charging": self.charging, "interval": self.interval,
            "alerts": self.alerts, "marks": self.marks, "save": self.save,
            "threshold": self.threshold, "limit": self.limit,
        })
    }

    /// How much of the brightness is left to the animations, in percent
    pub fn factor(&self, battery: Option<Battery>) -> u8 {
        let low = battery.is_some_and(|b| !b.powered && b.level <= self.threshold);
        if self.save && low { self.limit } else { 100 }
    }
}

/// Remembers which marks were told.
#[derive(Default)]
pub struct Warner(Vec<u8>);

impl Warner {
    /// True: time for a warning. The level wavers, so a mark counts anew only 4 % above it.
    pub fn check(&mut self, power: &Power, battery: Battery) -> bool {
        self.0.retain(|mark| battery.level <= mark + 3);
        if battery.powered || !power.alerts {
            return false;
        }
        let marks = power.marks.into_iter().filter(|mark| *mark > 0 && battery.level <= *mark);
        let fresh: Vec<u8> = marks.filter(|mark| !self.0.contains(mark)).collect();
        self.0.extend(&fresh);
        !fresh.is_empty()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn at(level: u8) -> Battery {
        Battery { level, powered: false, full: false }
    }

    #[test]
    fn every_mark_warns_once() {
        let (power, mut warner) = (Power::default(), Warner::default());
        let told: Vec<u8> = [30, 20, 19, 21, 20, 9, 8, 24, 20, 3, 2].into_iter().filter(|l| warner.check(&power, at(*l))).collect();
        assert_eq!(told, [20, 9, 20, 3]);
        let cable = Battery { powered: true, ..at(3) };
        assert!(!Warner::default().check(&power, cable));
        assert!(!Warner::default().check(&Power { alerts: false, ..Power::default() }, at(3)));
    }

    #[test]
    fn saving_needs_a_low_battery_without_the_cable() {
        let power = Power { save: true, ..Power::default() };
        let cable = Battery { powered: true, ..at(10) };
        assert_eq!([Some(at(20)), Some(at(21)), Some(cable), None].map(|b| power.factor(b)), [40, 100, 100, 100]);
        assert_eq!(Power::default().factor(Some(at(1))), 100);
        assert_eq!(Power::read(&power.json()), power);
        assert_eq!(Power::read(&json!({"marks": [300, "x"], "limit": 0})), Power { limit: 1, ..Power::default() });
    }
}
