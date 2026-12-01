pub fn now_year() -> i32 {
    use chrono::Datelike;
    chrono::Utc::now().year()
}
