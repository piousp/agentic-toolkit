package fixture.metrics

object Shape {
  def pickTicket(id: Int): Int = {
    if (id > 0) {
      id
    } else {
      0
    }
  }

  def describeTicket(id: Int): String = s"ticket $id"
}
