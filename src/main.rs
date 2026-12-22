use rusqlite::{params, Connection};
use serde::Serialize;
use std::{env, error::Error, fs, path::Path};

const SCHEMA: &str = include_str!("../sql/schema.sql");
const FAULTY: &str = include_str!("../sql/dropped_customers.sql");
const REPAIRED: &str = include_str!("../sql/repaired.sql");
const MISATTRIBUTED: &str = include_str!("../sql/misattributed.sql");
const SQLITE_VERSION: &str = "3.54.1";
const LINEAGE: &str = "sqlite-completed-orders-v1";

#[derive(Serialize)]
struct Order {
    id: u32,
    customer_id: u32,
    status: &'static str,
}

#[derive(Serialize)]
struct Candidate {
    format: &'static str,
    lineage: &'static str,
    split: &'static str,
    seed: u32,
    sqlite_version: &'static str,
    task: &'static str,
    schema_sql: &'static str,
    customer_ids: [u32; 4],
    orders: Vec<Order>,
    faulty_query: &'static str,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
struct Count {
    customer_id: u32,
    completed_orders: u32,
}

#[derive(Serialize)]
struct Trace {
    variant: &'static str,
    query: &'static str,
    rows: Vec<Count>,
}

#[derive(Serialize)]
struct Evidence {
    format: &'static str,
    lineage: &'static str,
    seed: u32,
    sqlite_version: &'static str,
    traces: [Trace; 3],
}

fn candidate(seed: u32) -> Candidate {
    let mut orders = Vec::new();
    let mut push = |customer_id, status| {
        orders.push(Order {
            id: orders.len() as u32 + 1,
            customer_id,
            status,
        });
    };
    push(2, "canceled");
    push(3, "completed");
    push(4, "completed");
    push(4, "canceled");
    let mut state = seed;
    for _ in 0..8 {
        // Fixed 32-bit LCG, independent of platform and library RNG versions.
        state = state.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
        let customer_id = 3 + (state >> 31);
        let status = if state & (1 << 30) == 0 {
            "completed"
        } else {
            "canceled"
        };
        push(customer_id, status);
    }
    Candidate {
        format: "sqlite-repair-candidate/1",
        lineage: LINEAGE,
        split: "public-development",
        seed,
        sqlite_version: SQLITE_VERSION,
        task: "Count completed orders for every customer, including customers with zero.",
        schema_sql: SCHEMA,
        customer_ids: [1, 2, 3, 4],
        orders,
        faulty_query: FAULTY,
    }
}

fn trace(db: &Connection, variant: &'static str, query: &'static str) -> rusqlite::Result<Trace> {
    let mut statement = db.prepare(query)?;
    let rows = statement
        .query_map([], |row| {
            Ok(Count {
                customer_id: row.get(0)?,
                completed_orders: row.get(1)?,
            })
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(Trace {
        variant,
        query,
        rows,
    })
}

fn replay(candidate: &Candidate) -> Result<Evidence, Box<dyn Error>> {
    let db = open_fixture(candidate)?;
    Ok(Evidence {
        format: "sqlite-repair-replay/1",
        lineage: candidate.lineage,
        seed: candidate.seed,
        sqlite_version: SQLITE_VERSION,
        traces: [
            trace(&db, "dropped-customers", candidate.faulty_query)?,
            trace(&db, "misattributed", MISATTRIBUTED)?,
            trace(&db, "repaired", REPAIRED)?,
        ],
    })
}

fn open_fixture(candidate: &Candidate) -> Result<Connection, Box<dyn Error>> {
    let mut db = Connection::open_in_memory()?;
    let version: String = db.query_row("SELECT sqlite_version()", [], |row| row.get(0))?;
    if version != SQLITE_VERSION {
        return Err(format!("expected SQLite {SQLITE_VERSION}, got {version}").into());
    }
    db.execute_batch(candidate.schema_sql)?;
    load_fixture(&mut db, candidate)?;
    db.pragma_update(None, "query_only", true)?;
    Ok(db)
}

fn load_fixture(db: &mut Connection, candidate: &Candidate) -> rusqlite::Result<()> {
    let transaction = db.transaction()?;
    for id in candidate.customer_ids {
        transaction.execute("INSERT INTO customers (id) VALUES (?1)", [id])?;
    }
    for order in &candidate.orders {
        transaction.execute(
            "INSERT INTO orders (id, customer_id, status) VALUES (?1, ?2, ?3)",
            params![order.id, order.customer_id, order.status],
        )?;
    }
    transaction.commit()
}

fn write_json(path: &Path, record: &impl Serialize) -> Result<(), Box<dyn Error>> {
    let json = serde_json::to_string_pretty(record)?;
    fs::write(path, json + "\n")?;
    Ok(())
}

fn main() -> Result<(), Box<dyn Error>> {
    // Discard argv[0]. The remaining values select the fixture seed and output directory.
    let mut args = env::args_os().skip(1); // nosemgrep: args-os
    let (Some(seed), Some(output), None) = (args.next(), args.next(), args.next()) else {
        return Err("usage: sqlite-repair-pilot SEED NEW_OUTPUT_DIRECTORY".into());
    };
    let seed = seed.to_str().ok_or("seed must be a u32")?.parse::<u32>()?;
    let candidate = candidate(seed);
    let evidence = replay(&candidate)?;
    let output = Path::new(&output);
    fs::create_dir(output)?;
    write_json(&output.join("candidate.json"), &candidate)?;
    write_json(&output.join("replay.json"), &evidence)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bundled_sqlite_replays_all_variants() {
        let candidate = candidate(42);
        let [dropped, shifted, repaired] = replay(&candidate).unwrap().traces;
        assert_eq!(
            dropped
                .rows
                .iter()
                .map(|row| row.customer_id)
                .collect::<Vec<_>>(),
            [3, 4]
        );
        assert_eq!(repaired.rows.len(), 4);
        assert_eq!(repaired.rows[0].completed_orders, 0);
        assert_eq!(repaired.rows[1].completed_orders, 0);
        assert_ne!(shifted.rows, repaired.rows);
        let total = |rows: &[Count]| rows.iter().map(|row| row.completed_orders).sum::<u32>();
        assert_eq!(total(&shifted.rows), total(&repaired.rows));
    }
}
