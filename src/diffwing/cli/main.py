import typer

app = typer.Typer(
    add_completion=False,  # シェル補完を設定するオプションを追加しない。
    no_args_is_help=True,  # 引数なしで起動したときもヘルプを表示する。
    rich_markup_mode=None,  # ヘルプを装飾のないテキストで表示する。
    # 最初のサブコマンドを追加するまでは、使い方の COMMAND [ARGS]... を省く。
    subcommand_metavar="",
)


# モジュールの読み込み時に、デコレーターが root を CLI 全体のコールバックとして登録する。
# --help は Typer が自動で用意し、root を呼び出さずに下の docstring を説明文として使う。
@app.callback()
def root() -> None:
    """Diffwing は開発中です。現在はヘルプのみ利用できます。"""


def main() -> None:
    app()
