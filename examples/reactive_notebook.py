"""Run with python examples/reactive_notebook.py after installing Forma."""

from forma.notebook import Notebook


def main():
    book = Notebook()
    sheet = book.add_cell("side := 12", "sheet")
    book.add_cell("volume(t) := t*(side - 2*t)^2", "formula")
    cut = book.add_cell("cut := 2", "cut")
    report = book.add_cell('print("volume", volume(cut))', "report")

    book.check_cell(report)
    book.run_all()
    print(*book.cell(report).outputs)

    # Change the sheet and keep the cut fixed. The independent cut cell stays clean.
    print("invalidated", *book.replace_cell(sheet, "side := 18"))
    book.run_stale()
    print(*book.cell(report).outputs)
    print("cut runs", book.cell(cut).run_count)


if __name__ == "__main__":
    main()
