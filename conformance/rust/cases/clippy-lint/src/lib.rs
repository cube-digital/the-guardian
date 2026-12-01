// Restriction lint, off by default: opted into so the unwrap defect fires. clone_on_copy fires by default.
#![warn(clippy::unwrap_used)]

pub fn parse_port(text: &str) -> u16 {
    text.parse::<u16>().unwrap()
}

pub fn double_count(count: u32) -> u32 {
    let copy = count.clone();
    copy * 2
}
