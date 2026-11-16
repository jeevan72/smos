//! One coarse Python call builds the retrieval features. Search stays in Python
//! to preserve its rounding, cutoff, and stable ordering exactly.
use pyo3::prelude::*;
use std::collections::{HashMap, HashSet};

type Feature = (HashMap<String, f64>, HashSet<String>, bool);
type IndexData = (
    HashMap<String, f64>,
    Vec<Feature>,
    HashMap<String, Vec<usize>>,
);

// Input has already undergone Python's Unicode casefold and wi-fi replacement.
// Scan bytes with exactly the ASCII character classes of the Python regex.
fn tokens<'a>(text: &'a str, stop_words: &HashSet<String>) -> Vec<&'a str> {
    let bytes = text.as_bytes();
    let mut result = Vec::new();
    let mut i = 0;
    while i < bytes.len() {
        if !bytes[i].is_ascii_lowercase() && !bytes[i].is_ascii_digit() {
            i += 1;
            continue;
        }
        let start = i;
        i += 1;
        while i < bytes.len()
            && (bytes[i].is_ascii_lowercase()
                || bytes[i].is_ascii_digit()
                || b"+._-".contains(&bytes[i]))
        {
            i += 1;
        }
        let word = &text[start..i];
        if word.len() > 1 && !stop_words.contains(word) {
            result.push(word);
        }
    }
    result
}

fn build(documents: Vec<(String, String, bool)>, stop_words: HashSet<String>) -> IndexData {
    let mut counts = HashMap::<String, usize>::new();
    // Preserve first-token order for Python's floating-point normalization sum.
    let mut term_counts = Vec::with_capacity(documents.len());
    let mut stems_and_flags = Vec::with_capacity(documents.len());
    for (content, stem, learned) in &documents {
        let mut positions = HashMap::<&str, usize>::new();
        let mut terms = Vec::<(String, usize)>::new();
        for token in tokens(content, &stop_words) {
            if let Some(&position) = positions.get(token) {
                terms[position].1 += 1;
            } else {
                positions.insert(token, terms.len());
                terms.push((token.to_owned(), 1));
                *counts.entry(token.to_owned()).or_default() += 1;
            }
        }
        term_counts.push(terms);
        stems_and_flags.push((
            tokens(stem, &stop_words)
                .into_iter()
                .map(str::to_owned)
                .collect::<HashSet<_>>(),
            *learned,
        ));
    }
    let total = documents.len() as f64;
    let idf: HashMap<String, f64> = counts
        .into_iter()
        .map(|(token, count)| (token, ((total + 1.0) / (count as f64 + 1.0)).ln() + 1.0))
        .collect();
    let mut features = Vec::with_capacity(documents.len());
    let mut postings = HashMap::<String, Vec<usize>>::new();
    for (index, (terms, (stems, learned))) in term_counts
        .into_iter()
        .zip(stems_and_flags)
        .enumerate()
    {
        let values: Vec<_> = terms
            .into_iter()
            .map(|(token, count)| {
                let value = count as f64 * idf[&token];
                (token, value)
            })
            .collect();
        let norm = values.iter().map(|(_, value)| value * value).sum::<f64>().sqrt();
        let mut keys = stems.clone();
        keys.extend(values.iter().map(|(token, _)| token.clone()));
        for token in keys {
            postings.entry(token).or_default().push(index);
        }
        let vector = if norm == 0.0 {
            HashMap::new()
        } else {
            values.into_iter().map(|(token, value)| (token, value / norm)).collect()
        };
        features.push((vector, stems, learned));
    }
    (idf, features, postings)
}

#[pyfunction]
fn build_index(
    py: Python<'_>,
    documents: Vec<(String, String, bool)>,
    stop_words: HashSet<String>,
) -> IndexData {
    py.detach(move || build(documents, stop_words))
}

#[pymodule]
fn smos_rag_native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("INDEX_VERSION", 1)?;
    module.add_function(wrap_pyfunction!(build_index, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn token_classes_match_python_contract() {
        let stop = HashSet::from(["the".into()]);
        assert_eq!(tokens("+wifi c++ x.y __ls 7 42 a the straße 中文 ßss", &stop),
            vec!["wifi", "c++", "x.y", "ls", "42", "stra", "ss"]);
    }

    #[test]
    fn index_includes_stems_and_empty_documents() {
        let (idf, features, postings) = build(vec![
            ("radio radio".into(), "wifi".into(), true),
            ("wifi radio".into(), "network".into(), false),
            ("".into(), "empty".into(), false),
        ], HashSet::new());
        assert_eq!(postings["wifi"], vec![0, 1]);
        assert_eq!(postings["radio"], vec![0, 1]);
        assert_eq!(features[0].0["radio"], 1.0);
        assert!(features[0].2);
        assert!(features[2].0.is_empty());
        assert!((idf["radio"] - ((4.0_f64 / 3.0).ln() + 1.0)).abs() < 1e-12);
    }
}
