# Fresh photo holdout results

Inputs, fixture generator and team-authored labels were committed in `0cdbfb3` before either engine ran. The frozen engines come from `57eea40`. The [protocol](PROTOCOL.md) describes the transformations and their scope.

| Check | Frozen v8 | Frozen v9 |
| --- | ---: | ---: |
| Decision, route and payout agreement | 13/24 | 18/24 |
| Missed reviews among review labels | 10/14 | 5/14 |
| Unnecessary escalations among automatic labels | 1/10 | 1/10 |
| Fraud-review routing precision and recall | 3/4, 3/8 | 4/5, 4/8 |
| Unresolved evidence IDs | 0 | 0 |

Five cases moved into agreement and zero moved out. V9 caught the 1.5% centered crop (P06) and identified four claims where annotated views omitted the declared impact area (P13, P14, P15, P19). It still missed:

- **P07, P08, P10, P12:** a 2.5% centered crop, a 5% centered crop, an asymmetric crop, and a brightened 2% crop. Each is a known reuse and was paid automatically.
- **P20:** a side view plus an unannotated oblique view did not verify rear damage. Both engines paid automatically.
- **P21:** an independently drawn lookalike with the same front view and palette as P01 triggered fraud review in both engines.

The two engines used the same ordered synthetic inputs. Camera angles include annotated orthogonal views and affine-sheared quarter-view drawings. These results measure routing agreement on this suite. They leave real photo performance and real fraud detection unmeasured. No rule was tuned after the run.

## Reproduce and inspect

From the repository root after README setup:

```powershell
.\.venv\Scripts\python.exe -m vericlaim.photo_holdout
.\.venv\Scripts\python.exe -m vericlaim.review serve
```

The report and archives are under `data/raw/vericlaim-photo-holdout/`. The dashboard lists remaining v9 [missed reviews](http://127.0.0.1:8765/evaluation?comparison=photos-fresh&show=missed-reviews), [unnecessary escalations](http://127.0.0.1:8765/evaluation?comparison=photos-fresh&show=unnecessary-escalations), and [regressions](http://127.0.0.1:8765/evaluation?comparison=photos-fresh&show=regressions). Each case shows both decisions, the reference rationale, and archived photos. The earlier F01–F24 retest is still available in **Photo retest**.
