// Top 5 by 20-day momentum, 0.2 each, monthly.
use std::collections::{BTreeMap, BTreeSet};
use std::{env, fs};

fn main() {
    let args: Vec<String> = env::args().collect();
    let option = |name: &str| args[args.iter().position(|a| a == name).expect(name) + 1].clone();

    let text = fs::read_to_string(option("--data")).expect("read prices");
    let mut dates = BTreeSet::new();
    let mut closes: BTreeMap<&str, Vec<f64>> = BTreeMap::new();
    for line in text.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        dates.insert(f[0]);
        closes.entry(f[1]).or_default().push(f[5].parse().expect("close"));
    }
    let dates: Vec<&str> = dates.into_iter().collect();

    let mut out = String::from("date,ticker,weight\n");
    for i in 20..dates.len() {
        if dates[i][..7] == dates[i - 1][..7] {
            continue;
        }
        let mut rank: Vec<(f64, &str)> = closes.iter().map(|(t, c)| (c[i] / c[i - 20], *t)).collect();
        rank.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap().then(a.1.cmp(b.1)));
        for (_, ticker) in rank.iter().take(5) {
            out += &format!("{},{},0.2\n", dates[i], ticker);
        }
    }
    fs::write(option("--out"), out).expect("write weights");
}
