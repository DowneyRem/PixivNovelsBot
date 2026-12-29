"""下载文件上的开源阅读入口。"""

from keyboards import import_to_legado_keyboard


def test_import_keyboard_carries_work_link() -> None:
	link = "https://www.pixiv.net/novel/show.php?id=18012577"
	markup = import_to_legado_keyboard(link)
	urls = [button.url for row in markup.inline_keyboard for button in row if button.url]

	assert "https://t.me/PixivSource" in urls
	assert "https://pixivsource.pages.dev/Download" in urls
	assert any(url.endswith("/pixiv.json") for url in urls)
	assert any("legado://import/addToBookshelf" in url and link in url for url in urls)
