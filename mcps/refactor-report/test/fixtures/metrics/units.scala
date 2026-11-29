package fixture.metrics

object Units {
  def container(rows: List[Int]): List[Int] = {
    def nested(value: Int): Int =
      if (value > 0) 1 else if (value < 0) -1 else 0
    rows.map(row => if (row > 0) nested(row) else 0)
  }
}
