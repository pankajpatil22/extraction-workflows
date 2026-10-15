export function CountsTable({ value }: { value: any }) {
  if (!value?.rows || !value?.columns) return null;
  return (
    <div className="counts-view">
      <table>
        <thead>
          <tr>
            <th>Reported database</th>
            {value.columns.map((column: string) => (
              <th key={column}>{column}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {value.rows.map((row: any, index: number) => (
            <tr key={row.database + index}>
              <th>{row.database}</th>
              {value.columns.map((column: string) => (
                <td key={column}>
                  {row.counts[column] === null ||
                  row.counts[column] === undefined ? (
                    <span className="badge pending">Missing / unreadable</span>
                  ) : (
                    row.counts[column]
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {value.missing_data?.map((item: string) => (
        <p className="hint" key={item}>
          {item}
        </p>
      ))}
      <small>
        Source-reported counts by distance band. These are not unique-property
        totals or environmental classifications.
      </small>
    </div>
  );
}
