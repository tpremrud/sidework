import Study from "./study";
import catalog from "../catalog.json";

export default function Page() {
  const { runId, task, products } = catalog;
  return <Study runId={runId} task={task} products={products} />;
}
