# Top 5 by 20-day momentum, 0.2 each, monthly.
args <- commandArgs(trailingOnly = TRUE)
option <- function(name) args[match(name, args) + 1]

prices <- read.csv(option("--data"), colClasses = c(date = "character", ticker = "character"))
dates <- sort(unique(prices$date))
closes <- tapply(prices$close, list(prices$date, prices$ticker), identity)  # rows are dates, columns are tickers

lines <- "date,ticker,weight"
for (i in 21:length(dates)) {
  if (substr(dates[i], 1, 7) == substr(dates[i - 1], 1, 7)) next
  momentum <- closes[i, ] / closes[i - 20, ]
  top <- colnames(closes)[order(-momentum, colnames(closes))][1:5]
  lines <- c(lines, paste(dates[i], top, "0.2", sep = ","))
}
writeLines(lines, option("--out"))
