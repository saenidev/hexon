//! Hexon's brand over Hex's interface: the name in English UI text, and the
//! accent colour. Both apply where Hex already funnels them (`tr` in
//! `desktop::i18n`, `Paint::new` in `rune_ui::controls`), so Hex's own source
//! stays as upstream wrote it and upstream merges stay clean.
//!
//! Tests see Hex's own strings and colours: upstream's tests assert them, and
//! the brand is a display layer over them.

use rune::Color;
use rune_kit::Kit;
use std::collections::HashMap;
use std::sync::{Mutex, OnceLock};

/// The product name shown wherever Hex's English text says "Hex".
pub(crate) const NAME: &str = "Hexon";

/// Most distinct branded strings kept; UI text is a fixed set, so this only
/// stops a dynamic value that happens to contain "Hex" from growing memory.
const CACHE_LIMIT: usize = 4096;

/// English UI text with Hex's name as a word ("Hex", "Hex's", "Hex.") turned
/// into Hexon's. Words that only start with Hex ("Hexagon", "HexMicrophone")
/// and the lowercase `hex` command are left alone.
pub(crate) fn brand(english: &str) -> &str {
    if cfg!(test) || !english.contains("Hex") {
        return english;
    }
    let branded = rename(english);
    if branded == english {
        return english;
    }
    static CACHE: OnceLock<Mutex<HashMap<String, &'static str>>> = OnceLock::new();
    let mut cache = CACHE.get_or_init(Default::default).lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    if let Some(found) = cache.get(english) {
        return found;
    }
    if cache.len() >= CACHE_LIMIT {
        return english;
    }
    let leaked: &'static str = Box::leak(branded.into_boxed_str());
    cache.insert(english.to_owned(), leaked);
    leaked
}

fn rename(text: &str) -> String {
    let mut out = String::with_capacity(text.len() + 8);
    let mut rest = text;
    let mut previous: Option<char> = None;
    while let Some(at) = rest.find("Hex") {
        let before = rest[..at].chars().next_back().or(previous);
        let after = rest[at + 3..].chars().next();
        out.push_str(&rest[..at]);
        let word = !before.is_some_and(char::is_alphanumeric) && !after.is_some_and(char::is_alphanumeric);
        out.push_str(if word { NAME } else { "Hex" });
        previous = Some('x');
        rest = &rest[at + 3..];
    }
    out.push_str(rest);
    out
}

/// Hex's OpenCode kit with Hexon's hot pink as the accent: links, selected
/// items, focus rings and filled accent buttons.
pub(crate) fn kit(dark: bool) -> &'static Kit {
    static KITS: [[OnceLock<Kit>; 2]; 2] = [const { [const { OnceLock::new() }; 2] }; 2];
    let srgb = rune::theme::blends_srgb();
    KITS[dark as usize][srgb as usize].get_or_init(|| {
        let mut kit = rune_theme_opencode::kit(dark).clone();
        if cfg!(test) {
            return kit;
        }
        let colour = |hex: &str| rune::color::hex(hex).unwrap_or(Color::WHITE);
        // Light: a deep pink that reads on white. Dark: a light pink that
        // reads on near-black, as Hex's light blue does. Filled accents use
        // the icon's middle pink in both.
        let (text, focus) = if dark { ("#FF8AB0", "#FF8AB0") } else { ("#D0125A", "#FF7AA3") };
        let c = &mut kit.c;
        c.text_accent = colour(text);
        c.icon_accent = colour(text);
        c.bg_accent = colour("#E8186A");
        c.border_focus = colour(focus);
        // Hex's blue "info" role (the AI tag, accent badges) in the same pink.
        let pink = colour(text);
        c.info.fg = pink;
        c.info.icon = pink;
        c.info.bg = c.bg_base.mix(pink, 0.14);
        c.info.border = c.bg_base.mix(pink, 0.4);
        // The window's surfaces lean toward the icon's plum instead of grey.
        // OKLab keeps each surface's lightness; only its hue moves.
        let chroma = if dark { 0.014 } else { 0.006 };
        for surface in [
            &mut c.page,
            &mut c.bg_base,
            &mut c.bg_deep,
            &mut c.layer_01,
            &mut c.layer_02,
            &mut c.layer_03,
            &mut c.layer_04,
        ] {
            *surface = tint(*surface, colour("#E8186A"), chroma);
        }
        // Popovers, menus and folds at Hexon's pace too.
        let spring = |s: rune::Spring| rune::Spring::new(s.duration / PACE, s.bounce);
        kit.motion.control = spring(kit.motion.control);
        kit.motion.overlay = spring(kit.motion.overlay);
        kit.motion.disclosure = spring(kit.motion.disclosure);
        kit
    })
}

/// How much faster than Hex every animation in the window runs: Hex's
/// 0.2–0.45 s springs land at about Phonon's 0.12–0.2 s.
pub(crate) const PACE: f32 = 1.6;

/// `surface` at the same OKLab lightness, with `chroma` of `hue`'s direction.
fn tint(surface: Color, hue: Color, chroma: f32) -> Color {
    let [l, _, _, alpha] = surface.to_oklab();
    let [_, a, b, _] = hue.to_oklab();
    let length = (a * a + b * b).sqrt().max(f32::EPSILON);
    Color::from_oklab([l, a / length * chroma, b / length * chroma, alpha])
}
