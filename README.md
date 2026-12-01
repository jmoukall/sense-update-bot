# SENSE Update Bot

A weekly Slack update for the SENSE pipeline in Pipedrive.

The job loads the current SENSE deals, compares them with the snapshot it saved seven days earlier, and posts a summary in Slack. People can open the new, increased, and decreased deals from that same message.

## The weekly post

Deals come from a Pipedrive filter, and the bot keeps the ones in the SENSE pipeline. It adds up two totals. The unweighted total is the sum of deal values. The weighted total multiplies each value by the probability of the deal's stage. Deals in stages 11, 59, and 60 are left out of both totals.

That list is compared with the deals stored under the date from seven days ago. A deal that was not in that snapshot is new. A deal in both snapshots is listed as increased or decreased when its value changed. The post also shows how far today's unweighted and weighted totals moved from last week's, as a dollar change and a percent. When last week's total was zero, the percent is shown as N/A.

The Slack message is titled "Weekly Pipedrive Deal Updates" and dated with the day it ran. It shows the pipeline overview, the count of new deals, the count of deals whose value went up, and the count of deals whose value went down, then a short summary. If nothing changed, the summary says so.

After the message is sent, today's full deal list and the comparison are saved. The next weekly run uses that deal list as its baseline.

## Deal details

Each of the three groups has a View Details button. Choosing it expands that group in the same message: deal number, title, and value, plus the owner on a new deal and the amount the value moved on a change. Hide Details collapses it again. One group can be open while another stays closed. A long group shows the first 20 deals and says how many were left out.

The buttons work when the message was posted with the Slack bot. A webhook post is the same summary without those buttons. Opening or closing a section uses the comparison saved for today, and falls back to yesterday's comparison when today's is missing.

A separate run can store the current deals under last week's date. The following weekly post then has a baseline to compare against.
