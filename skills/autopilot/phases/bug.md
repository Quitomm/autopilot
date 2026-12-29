# A bug

1. **One command that shows it.** Before any theory, get a test, script or click path that fails the way the person described. Make it fast and the same every time; that command is most of the work. Cannot reproduce it: say what you tried and ask for the one thing that is missing.
2. **Shrink it** until everything left is needed to fail.
3. **Three to five possible causes**, each with what you would see if it were true. Test the likeliest first, one change at a time, with probes you can find again (`[dbg-…]`).
4. **Fix the cause where all its callers pass**, not where it hurt. Look for the same mistake nearby.
5. The command from step 1 becomes the test. Take the probes out.

Then size the fix as usual: most are small and end here with two lines, the cause and the cure. A large one goes on from the choice.
