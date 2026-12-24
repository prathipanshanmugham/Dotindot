import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";

// A long list, a page at a time. What is ticked with "All" is only what is on the screen, so give the delete kit `shown`, not every row.
//   const list = useShowMore(rows, 200);   list.shown.map(…);   {list.more}
export const useShowMore = (rows, step = 200) => {
  const [most, setMost] = useState(step);
  const total = rows?.length || 0;
  useEffect(() => { setMost(step); }, [rows, step]);           // a new filter starts at the top again
  const shown = useMemo(() => (rows || []).slice(0, most), [rows, most]);
  return {
    shown,
    more: total > most ? (
      <div className="flex flex-wrap items-center justify-center gap-3 px-4 py-3 text-xs text-gray-500" data-testid="show-more">
        Showing {most} of {total}
        <Button variant="outline" size="sm" className="h-8" onClick={() => setMost((m) => m + step)}>Show {Math.min(step, total - most)} more</Button>
      </div>
    ) : null,
  };
};
