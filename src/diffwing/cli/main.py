import sys
from io import StringIO, TextIOWrapper
from typing import Annotated

import typer
from typer.core import TyperCommand

app = typer.Typer(
    add_completion=False,  # シェル補完を設定するオプションを追加しない。
    no_args_is_help=False,  # 引数なしなら対話を開始する。
    rich_markup_mode=None,  # ヘルプを装飾のないテキストで表示する。
)


@app.callback(invoke_without_command=True)
def root(ctx: typer.Context) -> None:
    """引数なしで対話します。未登録の作業場所では端末で信頼する範囲を確認します。

    実行中は Ctrl+C で中断を確認します。/new で新しい会話、/exit または Ctrl+D で終了します。
    """
    if ctx.invoked_subcommand is not None:
        return
    if sys.stdin is None or sys.stdout is None:
        typer.echo("対話には標準入力と標準出力が必要です。", err=True)
        raise typer.Exit(code=2)

    # --help や別のコマンドでは対話用の処理を読み込まない。
    from diffwing.application import AgentService
    from diffwing.providers.mock.fixed import fixed_response
    from diffwing.tui.interactive import run_interactive

    status = run_interactive(
        service=AgentService(responder=fixed_response),
        stdin=sys.stdin,
        stdout=sys.stdout,
        stderr=sys.stderr if sys.stderr is not None else StringIO(),
    )
    raise typer.Exit(code=status)


class _ExecCommand(TyperCommand):
    def parse_args(self, ctx, args: list[str]) -> list[str]:
        # Typer の既定の診断は余分な引数や「-」で始まる依頼本文を表示する。
        try:
            return super().parse_args(ctx, args)
        except typer.TyperException:
            ctx.fail(
                "exec --json に依頼文を1件指定してください。- で始まる本文の前には -- を置きます。"
            )


@app.command("exec", cls=_ExecCommand)
def exec_command(
    prompt: Annotated[
        str | None,
        typer.Argument(help="依頼文。省略または - で標準入力を使います。"),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="進捗と固定応答を JSON Lines で出力します（必須）。")
    ] = False,
) -> None:
    """信頼済みの作業場所で1件実行します。依頼文と併用した標準入力は補足資料です。

    実行中は Ctrl+C で確認せずに中断を要求します。
    """
    if not json_output:
        typer.echo("exec には --json が必要です。", err=True)
        raise typer.Exit(code=2)
    if sys.stdout is None:
        typer.echo("標準出力を使用できません。", err=True)
        raise typer.Exit(code=1)

    from diffwing.application import AgentService
    from diffwing.exec.runner import run_exec
    from diffwing.providers.mock.fixed import fixed_response

    # 呼出し元のロケールにかかわらず、パイプ上の文字コードと改行を固定する。
    if isinstance(sys.stdin, TextIOWrapper):
        sys.stdin.reconfigure(encoding="utf-8", errors="strict", newline="")
    if isinstance(sys.stdout, TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict", newline="\n")
    status = run_exec(
        service=AgentService(responder=fixed_response),
        prompt=prompt,
        stdin=sys.stdin if sys.stdin is not None else StringIO(),
        stdout=sys.stdout,
        stderr=sys.stderr if sys.stderr is not None else StringIO(),
    )
    raise typer.Exit(code=status)


def main() -> None:
    app()
