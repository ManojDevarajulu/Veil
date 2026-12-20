const paths = {
  shield: "M12 3 5 6v5c0 4.500 3 8.200 7 10 4-1.800 7-5.500 7-10V6z M9 12l2 2 4-4",
  check: "M5 12.500 10 17 19 7",
  keep: "M12 5c-5 0-8.500 5-9.500 7 1 2 4.500 7 9.500 7s8.500-5 9.500-7c-1-2-4.500-7-9.500-7z M12 9.500a2.500 2.500 0 1 0 0 5 2.500 2.500 0 0 0 0-5z",
  copy: "M9 9h11v11H9z M5 15H4V4h11v1",
  download: "M12 4v11 M7 11l5 5 5-5 M5 20h14",
  alert: "M12 4 2.500 20h19z M12 10v4 M12 17.200v.1",
  undo: "M9 7 4 12l5 5 M4 12h10a6 6 0 0 1 6 6",
};

export function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d={paths[name]} />
    </svg>
  );
}
