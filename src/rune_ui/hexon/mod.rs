//! Hexon's own parts of the window: the refiner in Output, the sidebar's
//! name, and the selected row's tint. Hex's panes call in here at a few
//! marked points, so its files keep their upstream shape.

use std::cell::RefCell;
use std::path::PathBuf;

use rune::{Color, El, col, el, row, text};

use super::controls::{
    CardRow, Choice, METRICS, Paint, card, described_row, pulsing_dot, select_sized, setting_row,
    status_dot, toggle_row,
};
use super::modes::application_icon;
use super::settings::toggle_menu;
use super::{Menu, Ui};
use crate::app_settings::DictationPostProcessing;
use crate::dictation::refiner::{self, Status};

/// The writing modes the refiner was trained on, with what each is for.
const WRITING_MODES: &[(&str, &str, &str)] = &[
    ("minimal", "Minimal", "Cleans up, keeps your words"),
    ("casual", "Casual", "For chat: relaxed and plain"),
    ("formal", "Formal", "For email and work chat"),
    ("prompt", "Prompt", "For AI assistants, terminals and editors"),
];

/// Whether a mode's rewrite is the local refiner.
fn local(post: &DictationPostProcessing) -> bool {
    post.enabled
        && post
            .model
            .as_deref()
            .is_some_and(|model| model.split('/').next() == Some(refiner::PROVIDER))
}

/// The pinned writing mode, if any.
fn pinned(post: &DictationPostProcessing) -> Option<&str> {
    post.variant.as_deref().filter(|variant| !variant.is_empty())
}

/// The Output step for a mode the local refiner rewrites: its title and what
/// it does. `None` for an OpenCode rewrite, which Hex's own step describes.
pub(super) fn refiner_step(post: &DictationPostProcessing) -> Option<(String, String)> {
    if !local(post) {
        return None;
    }
    let detail = match pinned(post) {
        Some(mode) => format!("On this Mac · always {mode}"),
        None => "On this Mac · writing mode follows the app".to_owned(),
    };
    Some(("Correct with Phonon's refiner".to_owned(), detail))
}

/// Output's card for the refiner, while every dictation goes through it:
/// whether the model is ready, the writing mode, rounds, and what Hexon
/// reads and fixes around the model.
pub(super) fn refiner_card(ui: &Ui, p: Paint, layer: &mut Vec<El>) -> Option<El> {
    let post = &ui.settings.dictation_processing.default_mode.post_processing;
    if !local(post) {
        return None;
    }
    let rows: Vec<CardRow> = vec![
        status_row(p).into(),
        writing_mode_row(ui, p, post, layer).into(),
        rounds_row(p).into(),
        described_row(
            p,
            "refiner-context",
            "Reads around the cursor",
            Some((
                "Names on screen and the words before your cursor, so they come out spelled right"
                    .to_owned(),
                p.muted(),
            )),
            el(),
        )
        .into(),
        described_row(
            p,
            "refiner-fixes",
            "Fixes after the model",
            Some((
                "Numbers and money in digits · spoken lists and new lines · a dropped \"Okay,\" \
                 put back · restarts dropped · words the model lost restored"
                    .to_owned(),
                p.muted(),
            )),
            el(),
        )
        .into(),
    ];
    Some(
        col()
            .key("refiner")
            .gap(METRICS.label_gap)
            .child(
                row()
                    .key("header-row")
                    .mx(METRICS.row_px)
                    .gap(8.0)
                    .center_y()
                    .child(p.section_label("Phonon's refiner").grow(1.0))
                    .child(
                        text("Runs on this Mac")
                            .key("hint")
                            .font(p.k.ty.small)
                            .color(p.faint()),
                    ),
            )
            .child(card(p, "card", rows)),
    )
}

fn status_row(p: Paint) -> El {
    let (label, colour, dot) = match refiner::status() {
        Status::Ready => ("Ready".to_owned(), p.success(), status_dot(p.success())),
        Status::Loading => ("Loading the model…".to_owned(), p.accent(), pulsing_dot(p.accent())),
        Status::Stopped => (
            "Starts with your next dictation".to_owned(),
            p.muted(),
            status_dot(p.faint()),
        ),
        Status::Failed(reason) => (reason, p.danger(), status_dot(p.danger())),
    };
    described_row(p, "refiner-status", "Model", Some((label, colour)), dot)
}

fn writing_mode_row(
    ui: &Ui,
    p: Paint,
    post: &DictationPostProcessing,
    layer: &mut Vec<El>,
) -> El {
    let current = pinned(post);
    let choose = |variant: Option<&'static str>| -> Box<dyn Fn(&mut Ui)> {
        Box::new(move |ui: &mut Ui| {
            ui.open = None;
            ui.update(|settings| {
                settings.dictation_processing.default_mode.post_processing.variant =
                    variant.map(str::to_owned);
            });
        })
    };
    let mut choices = vec![Choice {
        label: "Follows the app".to_owned(),
        detail: Some("Prompt in assistants and terminals, formal in email, casual in chat".to_owned()),
        selected: current.is_none(),
        choose: choose(None),
    }];
    choices.extend(WRITING_MODES.iter().map(|&(id, name, hint)| Choice {
        label: name.to_owned(),
        detail: Some(hint.to_owned()),
        selected: current == Some(id),
        choose: choose(Some(id)),
    }));
    let (label, hint) = match current.and_then(|id| WRITING_MODES.iter().find(|m| m.0 == id)) {
        Some(&(_, name, hint)) => (name, hint),
        None => ("Follows the app", "Picked from the app you're dictating into"),
    };
    let control = select_sized(
        p,
        "refiner-mode-choice",
        "Writing mode",
        label,
        None,
        ui.open == Some(Menu::Pick("refiner-mode")),
        choices,
        |ui| toggle_menu(ui, Menu::Pick("refiner-mode")),
        layer,
        200.0,
    );
    setting_row(p, "refiner-mode", "Writing mode", Some(hint), control)
}

/// Rounds are on while `fork-rounds` exists in the support folder, the flag
/// `dictation::rounds` reads at each dictation.
fn rounds_flag() -> Option<PathBuf> {
    crate::app_paths::support_dir().ok().map(|dir| dir.join("fork-rounds"))
}

fn rounds_row(p: Paint) -> El {
    let on = rounds_flag().is_some_and(|flag| flag.exists());
    toggle_row(
        p,
        "refiner-rounds",
        "Finish while you pause",
        "Corrects what you've said at each pause, so letting go of the key has less left to do",
        on,
        move |ui: &mut Ui| {
            if let Some(flag) = rounds_flag() {
                let _ = if on {
                    std::fs::remove_file(&flag)
                } else {
                    std::fs::write(&flag, b"")
                };
            }
            // Nothing in the settings changed; this asks for a fresh frame.
            ui.update(|_| {});
        },
    )
}

/// The sidebar's top: Hexon's icon and name, above the panes.
pub(super) fn sidebar_header(ui: &Ui, p: Paint) -> El {
    let mut header = row()
        .key("hexon-header")
        .role("none")
        .h(34.0)
        .px(6.0)
        .mb(6.0)
        .gap(9.0)
        .center_y();
    if let Some(icon) = own_icon(ui) {
        header = header.child(application_icon("hexon-icon", &icon, 22.0));
    }
    header.child(
        text(crate::hexon_brand::NAME)
            .key("hexon-name")
            .font(p.title())
            .color(p.k.c.text_base),
    )
}

/// The running app's own icon, so the sidebar always shows what the Dock
/// does. None outside an app bundle (a development build) or while loading.
fn own_icon(ui: &Ui) -> Option<rune::Pixels> {
    thread_local! {
        static ICON: RefCell<Option<rune::Image>> = const { RefCell::new(None) };
    }
    let bundle = std::env::current_exe()
        .ok()?
        .ancestors()
        .nth(3)
        .filter(|path| path.extension().is_some_and(|ext| ext == "app"))?
        .to_path_buf();
    let cache = ui.modes.icon_cache.as_ref()?;
    ICON.with(|icon| {
        let mut icon = icon.borrow_mut();
        let image = icon.get_or_insert_with(|| cache.app_icon(&bundle, 22.0));
        (image.is_ready() && image.error().is_none()).then(|| image.pixels().clone())
    })
}

/// The selected sidebar row: a pink wash under it, and its icon in pink.
pub(super) fn selected_fill(p: Paint) -> Color {
    p.k.c.text_accent.alpha(if p.k.dark { 0.16 } else { 0.12 })
}

pub(super) fn selected_icon(p: Paint) -> Color {
    p.k.c.icon_accent
}
