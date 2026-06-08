use serde::Deserialize;
use serde_json::Value;
use std::process::Command;

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct LoadSnapshotArgs {
    mission_root: String,
    mission_id: String,
    runs_db: Option<String>,
    run_limit: u32,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct AppendChatArgs {
    mission_root: String,
    mission_id: String,
    runs_db: Option<String>,
    run_limit: u32,
    message: String,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct RenameMissionArgs {
    mission_root: String,
    mission_id: String,
    runs_db: Option<String>,
    run_limit: u32,
    title: String,
}

#[tauri::command]
fn load_snapshot(args: LoadSnapshotArgs) -> Result<Value, String> {
    run_mission_control_json(&args, None)
}

#[tauri::command]
fn append_chat(args: AppendChatArgs) -> Result<Value, String> {
    let load_args = LoadSnapshotArgs {
        mission_root: args.mission_root,
        mission_id: args.mission_id,
        runs_db: args.runs_db,
        run_limit: args.run_limit,
    };
    run_mission_control_json(&load_args, Some(args.message))
}

#[tauri::command]
fn rename_mission(args: RenameMissionArgs) -> Result<Value, String> {
    let helper = std::env::var("MISSION_CONTROL_HELPER").unwrap_or_else(|_| "ml".to_string());
    let mut command = Command::new(helper);
    command
        .arg("mission-control-rename")
        .arg("--mission-root")
        .arg(&args.mission_root)
        .arg("--mission-id")
        .arg(&args.mission_id)
        .arg("--title")
        .arg(&args.title)
        .arg("--run-limit")
        .arg(args.run_limit.to_string());
    if let Some(runs_db) = &args.runs_db {
        if !runs_db.trim().is_empty() {
            command.arg("--runs-db").arg(runs_db);
        }
    }

    let output = command
        .output()
        .map_err(|error| format!("failed to launch mission rename helper: {error}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        let stdout = String::from_utf8_lossy(&output.stdout);
        let detail = if stderr.trim().is_empty() {
            stdout
        } else {
            stderr
        };
        return Err(format!("mission rename helper failed: {}", detail.trim()));
    }
    serde_json::from_slice(&output.stdout)
        .map_err(|error| format!("mission rename helper returned invalid JSON: {error}"))
}

#[tauri::command]
fn discover_missions() -> Result<Value, String> {
    let helper = std::env::var("MISSION_CONTROL_HELPER").unwrap_or_else(|_| "ml".to_string());
    let output = Command::new(helper)
        .arg("mission-control-discover")
        .output()
        .map_err(|error| format!("failed to launch mission discovery helper: {error}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        let stdout = String::from_utf8_lossy(&output.stdout);
        let detail = if stderr.trim().is_empty() {
            stdout
        } else {
            stderr
        };
        return Err(format!(
            "mission discovery helper failed: {}",
            detail.trim()
        ));
    }
    serde_json::from_slice(&output.stdout)
        .map_err(|error| format!("mission discovery helper returned invalid JSON: {error}"))
}

fn run_mission_control_json(
    args: &LoadSnapshotArgs,
    append_chat: Option<String>,
) -> Result<Value, String> {
    let helper = std::env::var("MISSION_CONTROL_HELPER").unwrap_or_else(|_| "ml".to_string());
    let mut command = Command::new(helper);
    command
        .arg("mission-control-json")
        .arg("--mission-root")
        .arg(&args.mission_root)
        .arg("--mission-id")
        .arg(&args.mission_id)
        .arg("--run-limit")
        .arg(args.run_limit.to_string());
    if let Some(runs_db) = &args.runs_db {
        if !runs_db.trim().is_empty() {
            command.arg("--runs-db").arg(runs_db);
        }
    }
    if let Some(message) = append_chat {
        command.arg("--append-chat").arg(message);
    }

    let output = command
        .output()
        .map_err(|error| format!("failed to launch mission-control helper: {error}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        let stdout = String::from_utf8_lossy(&output.stdout);
        let detail = if stderr.trim().is_empty() {
            stdout
        } else {
            stderr
        };
        return Err(format!("mission-control helper failed: {}", detail.trim()));
    }
    serde_json::from_slice(&output.stdout)
        .map_err(|error| format!("mission-control helper returned invalid JSON: {error}"))
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![
            load_snapshot,
            append_chat,
            rename_mission,
            discover_missions
        ])
        .run(tauri::generate_context!())
        .expect("error while running Mission Control");
}
