import { getHdSettings } from "@helpdesk/shared/settings/hdSettings";

/** A part of a website by the first folder of its pages' address. */
export type Section = {
  name: string;
  /** The first folder of its pages' address. */
  folder: string;
  pages: number;
  /** The skip path that leaves the section out. */
  skip_path: string;
  isPicked: boolean;
};

/** What a website's index files name, before it is imported. */
export type SiteIndex = {
  sections: Omit<Section, "isPicked">[];
  /** Pages outside every section. */
  other_pages: number;
  /** The most pages one sync may read, from the settings. */
  page_limit: number;
  /** A site without Markdown is read from its HTML. */
  has_markdown: boolean;
};

/** The Page limit that fits the picked sections. Nothing when they fit already. */
export function limitNeeded(
  sections: Section[],
  index: SiteIndex
): number | undefined {
  const pages = pagesInPickedSections(sections, index);
  return pages > index.page_limit ? roundUpToTen(pages) : undefined;
}

/** The pages an import of the picked sections reads: theirs and those outside every section. */
function pagesInPickedSections(sections: Section[], index: SiteIndex): number {
  const picked = sections.filter((section) => section.isPicked);
  return picked.reduce(
    (sum, section) => sum + section.pages,
    index.other_pages
  );
}

export function roundUpToTen(pages: number): number {
  return Math.ceil(pages / 10) * 10;
}

/** Raises the Page limit of the Article import settings, which every import shares. */
export async function raisePageLimit(pages: number) {
  const settings = getHdSettings();
  // the save edits the loaded document
  await settings.get.promise;
  return settings.setValue.submit({ crawl_max_pages: pages });
}
