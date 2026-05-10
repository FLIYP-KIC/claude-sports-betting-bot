import { defineConfig } from "@trigger.dev/sdk";

export default defineConfig({
  project: "proj_buyuhinpznerrlsdetxs",
  maxDuration: 300,

  dirs: ["./src"],

  build: {
    extensions: [
      {
        name: "install-python",
        onBuildImage: async ({ execAsync }: { execAsync: (cmd: string) => Promise<void> }) => {
          await execAsync(
            "apt-get update -qq && apt-get install -y -qq python3 python3-pip python3-venv"
          );
          await execAsync(
            "pip3 install --break-system-packages -q " +
            "anthropic python-dotenv requests nba_api MLB-StatsAPI " +
            "nflreadpy pybaseball pandas numpy scipy openpyxl python-telegram-bot==20.7 " +
            "gspread google-auth google-auth-oauthlib"
          );
        },
      },
    ],
    additionalFiles: [
      "../run_daily.py",
      "../config.py",
      "../pipeline/**/*.py",
      "../analysis/**/*.py",
      "../agents/**/*.py",
      "../tracker/*.py",
      "../monitor/__init__.py",
      "../monitor/line_monitor.py",
      "../notifications/__init__.py",
      "../notifications/sender.py",
      "../notifications/bet_logger.py",
    ],
  },
});
