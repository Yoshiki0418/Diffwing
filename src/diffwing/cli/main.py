import sys

import typer

app = typer.Typer(
    add_completion=False,  # シェル補完を設定するオプションを追加しない。
    no_args_is_help=False,  # 引数なしなら対話を開始する。
    rich_markup_mode=None,  # ヘルプを装飾のないテキストで表示する。
    # 最初のサブコマンドを追加するまでは、使い方の COMMAND [ARGS]... を省く。
    subcommand_metavar="",
)


@app.callback(invoke_without_command=True)
def root(ctx: typer.Context) -> None:
    """1行ごとに固定応答を表示します。/new で新しい会話、/exit または Ctrl+D で終了します。"""
    if ctx.invoked_subcommand is not None:
        return

    # --help や別のコマンドでは対話用の処理を読み込まない。
    from diffwing.application import AgentService
    from diffwing.providers.mock.fixed import fixed_response
    from diffwing.tui.interactive import run_interactive

    status = run_interactive(
        service=AgentService(responder=fixed_response),
        stdin=sys.stdin,
        stdout=sys.stdout,
        stderr=sys.stderr,
    )
    raise typer.Exit(code=status)


def main() -> None:
    app()
