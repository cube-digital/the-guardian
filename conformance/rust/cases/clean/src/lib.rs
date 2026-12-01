use std::fmt;
use std::num::ParseIntError;
use std::str::FromStr;

/// Errors returned by [`parse_doubled`].
#[derive(Debug, PartialEq, Eq)]
pub enum ParseError {
    /// The input was empty after trimming whitespace.
    Empty,
    /// The input was not a valid `u32`.
    Invalid(ParseIntError),
    /// Doubling the value does not fit in a `u32`.
    Overflow,
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ParseError::Empty => write!(f, "input is empty"),
            ParseError::Invalid(err) => write!(f, "invalid number: {err}"),
            ParseError::Overflow => write!(f, "value overflows u32 when doubled"),
        }
    }
}

impl std::error::Error for ParseError {}

/// Parses a `u32` from `input` and returns twice its value.
///
/// Surrounding whitespace is ignored. Every failure is returned as a
/// [`ParseError`]; this function does not panic.
pub fn parse_doubled(input: &str) -> Result<u32, ParseError> {
    let trimmed = input.trim();
    if trimmed.is_empty() {
        return Err(ParseError::Empty);
    }
    let value = u32::from_str(trimmed).map_err(ParseError::Invalid)?;
    value.checked_mul(2).ok_or(ParseError::Overflow)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn doubles_a_valid_number() {
        assert_eq!(parse_doubled(" 21 "), Ok(42));
    }

    #[test]
    fn rejects_empty_input() {
        assert_eq!(parse_doubled("   "), Err(ParseError::Empty));
    }

    #[test]
    fn rejects_overflow() {
        assert_eq!(parse_doubled("3000000000"), Err(ParseError::Overflow));
    }
}
