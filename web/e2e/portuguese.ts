import { test, type Page } from "@playwright/test";

async function choosePortuguese(page: Page) {
  const language = page.getByRole("combobox", { name: /^(Language|Idioma)$/ });
  if (await language.count()) {
    await language.first().selectOption("pt-PT");
  }
}

test.beforeEach(async ({ page }) => {
  const goto = page.goto.bind(page);
  page.goto = async (url, options) => {
    const response = await goto(url, options);
    await choosePortuguese(page);
    return response;
  };
});
