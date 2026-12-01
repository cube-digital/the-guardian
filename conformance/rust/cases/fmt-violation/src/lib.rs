pub fn scale(values:&[i64],factor:i64)->Vec<i64>{
let mut out=Vec::new();
    for v in values{
            out.push(v*factor+1);
    }
  out
}

pub fn describe(first: &str, second: &str, third: &str, fourth: &str) -> String { format!("{first}-{second}-{third}-{fourth}-and-some-more-padding-text-to-exceed-the-limit") }

#[cfg(test)]
mod tests {
use super::*;
#[test]
fn scale_adds_one(){assert_eq!(scale(&[2],3),vec![7]);}
}
