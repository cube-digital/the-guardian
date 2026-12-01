pub fn add(left: i32, right: i32) -> i32 {
    left + right
}

#[cfg(test)]
mod tests {
    use super::*;

    // This assertion is deliberately false. 2 + 2 is 4, not 5.
    #[test]
    fn deliberately_false_assertion() {
        assert_eq!(add(2, 2), 5);
    }
}
