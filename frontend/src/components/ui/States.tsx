import type { ReactNode } from "react";
import styles from "./States.module.css";

export function Skeleton({ height = 14, width = "100%" }: { height?: number; width?: string }) {
  return <span className={styles.skeleton} style={{ height, width }} aria-hidden="true" />;
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className={styles.box}>
      <p className={styles.title}>{title}</p>
      <p className={styles.description}>{description}</p>
      {action && <div style={{ marginTop: "16px" }}>{action}</div>}
    </div>
  );
}

export function ErrorState({
  title = "Unable to load data",
  description,
  action,
}: {
  title?: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className={`${styles.box} ${styles.errorBox}`} role="alert">
      <p className={`${styles.title} ${styles.errorTitle}`}>{title}</p>
      <p className={styles.description}>{description}</p>
      {action && <div style={{ marginTop: "16px" }}>{action}</div>}
    </div>
  );
}
